from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd
import yaml

from trading_research.utils.hashing import sha256_file


DEFAULT_STRATEGY_NAME = "frozen-alpha-high-vol-v1-csi300-csi500-hold5"


@dataclass(frozen=True)
class BacktestReportResult:
    report_path: str
    metrics_path: str
    daily_returns_path: str
    stock_contribution_path: str
    metrics: dict[str, Any]
    qlib_rqalpha_reconciliation_path: str | None = None
    daily_returns_parquet_path: str | None = None
    stock_contribution_parquet_path: str | None = None
    chart_path: str | None = None
    report_metadata_path: str | None = None


@dataclass(frozen=True)
class ReviewArchiveResult:
    archive_path: str
    included_files: tuple[str, ...]


def build_first_validation_report(
    backtest_dir: str | Path,
    target_metadata_path: str | Path,
    output_dir: str | Path,
    strategy_name: str = DEFAULT_STRATEGY_NAME,
    qlib_daily_returns_path: str | Path | None = None,
    qlib_turnover_path: str | Path | None = None,
    reconciliation_diff_threshold: float = 0.01,
) -> BacktestReportResult:
    backtest_root = Path(backtest_dir)
    output_root = Path(output_dir)
    output_root.mkdir(parents=True, exist_ok=True)

    summary = json.loads((backtest_root / "summary.json").read_text(encoding="utf-8"))
    run_metadata = yaml.safe_load((backtest_root / "metadata.yml").read_text(encoding="utf-8"))
    target_metadata = json.loads(Path(target_metadata_path).read_text(encoding="utf-8"))
    portfolio = pd.read_csv(backtest_root / "portfolio.csv")
    daily_state = pd.read_csv(backtest_root / "daily_state.csv")
    order_submissions = pd.read_csv(backtest_root / "order_submissions.csv")
    trades = pd.read_csv(backtest_root / "trades.csv")
    stock_positions = pd.read_csv(backtest_root / "stock_positions.csv")
    turnover = _read_optional_csv(backtest_root / "turnover.csv")
    position_reconciliation = _read_optional_csv(backtest_root / "position_reconciliation.csv")

    daily_returns = build_daily_returns(portfolio, daily_state)
    stock_contribution = build_stock_contribution(
        trades=trades,
        stock_positions=stock_positions,
        starting_cash=_starting_cash(summary.get("starting_cash", 0.0)),
        portfolio_end_date=str(portfolio["date"].max()),
    )
    qlib_rqalpha_reconciliation = None
    if qlib_daily_returns_path is not None:
        qlib_rqalpha_reconciliation = build_qlib_rqalpha_reconciliation(
            qlib_daily_returns=pd.read_csv(qlib_daily_returns_path),
            rqalpha_daily_returns=daily_returns,
            qlib_turnover=_read_optional_csv(Path(qlib_turnover_path)) if qlib_turnover_path else None,
            rqalpha_turnover=turnover,
            diff_threshold=reconciliation_diff_threshold,
        )
    metrics = build_validation_metrics(
        summary=summary,
        run_metadata=run_metadata,
        target_metadata=target_metadata,
        daily_returns=daily_returns,
        daily_state=daily_state,
        order_submissions=order_submissions,
        trades=trades,
        stock_contribution=stock_contribution,
        turnover=turnover,
        position_reconciliation=position_reconciliation,
        stock_positions=stock_positions,
        portfolio=portfolio,
        qlib_rqalpha_reconciliation=qlib_rqalpha_reconciliation,
    )

    daily_returns_path = output_root / "daily_returns.csv"
    daily_returns_parquet_path = output_root / "daily_returns.parquet"
    stock_contribution_path = output_root / "stock_contribution.csv"
    stock_contribution_parquet_path = output_root / "stock_contribution.parquet"
    qlib_rqalpha_reconciliation_path = output_root / "qlib_rqalpha_reconciliation.csv"
    metrics_path = output_root / "first_validation_metrics.json"
    report_path = output_root / "first_validation_report.md"
    chart_path = output_root / "daily_returns.png"
    report_metadata_path = output_root / "metadata.yml"

    daily_returns.to_csv(daily_returns_path, index=False)
    daily_returns.to_parquet(daily_returns_parquet_path, index=False)
    stock_contribution.to_csv(stock_contribution_path, index=False)
    stock_contribution.to_parquet(stock_contribution_parquet_path, index=False)
    _write_daily_returns_chart(daily_returns, chart_path)
    if qlib_rqalpha_reconciliation is not None:
        qlib_rqalpha_reconciliation.to_csv(qlib_rqalpha_reconciliation_path, index=False)
    metrics["artifacts"] = {
        "backtest_metadata": str(backtest_root / "metadata.yml"),
        "backtest_metadata_sha256": sha256_file(backtest_root / "metadata.yml"),
        "daily_returns": str(daily_returns_path),
        "daily_returns_sha256": sha256_file(daily_returns_path),
        "daily_returns_parquet": str(daily_returns_parquet_path),
        "daily_returns_parquet_sha256": sha256_file(daily_returns_parquet_path),
        "stock_contribution": str(stock_contribution_path),
        "stock_contribution_sha256": sha256_file(stock_contribution_path),
        "stock_contribution_parquet": str(stock_contribution_parquet_path),
        "stock_contribution_parquet_sha256": sha256_file(stock_contribution_parquet_path),
        "daily_returns_png": str(chart_path),
        "daily_returns_png_sha256": sha256_file(chart_path),
    }
    if qlib_rqalpha_reconciliation is not None:
        metrics["artifacts"]["qlib_rqalpha_reconciliation"] = str(qlib_rqalpha_reconciliation_path)
        metrics["artifacts"]["qlib_rqalpha_reconciliation_sha256"] = sha256_file(qlib_rqalpha_reconciliation_path)
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    metrics["artifacts"]["metrics"] = str(metrics_path)
    metrics["artifacts"]["metrics_sha256"] = sha256_file(metrics_path)
    report_path.write_text(render_markdown_report(strategy_name, metrics), encoding="utf-8")
    report_metadata = {
        "strategy_name": strategy_name,
        "report_path": str(report_path),
        "metrics_path": str(metrics_path),
        "date_range": metrics["date_range"],
        "artifacts": metrics["artifacts"],
        "known_limitations": metrics["known_limitations"],
    }
    report_metadata_path.write_text(
        yaml.safe_dump(report_metadata, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    metrics["artifacts"]["report_metadata"] = str(report_metadata_path)
    metrics["artifacts"]["report_metadata_sha256"] = sha256_file(report_metadata_path)

    return BacktestReportResult(
        report_path=str(report_path),
        metrics_path=str(metrics_path),
        daily_returns_path=str(daily_returns_path),
        stock_contribution_path=str(stock_contribution_path),
        metrics=metrics,
        qlib_rqalpha_reconciliation_path=(
            str(qlib_rqalpha_reconciliation_path) if qlib_rqalpha_reconciliation is not None else None
        ),
        daily_returns_parquet_path=str(daily_returns_parquet_path),
        stock_contribution_parquet_path=str(stock_contribution_parquet_path),
        chart_path=str(chart_path),
        report_metadata_path=str(report_metadata_path),
    )


def build_daily_returns(portfolio: pd.DataFrame, daily_state: pd.DataFrame) -> pd.DataFrame:
    frame = portfolio.copy()
    frame["date"] = pd.to_datetime(frame["date"]).dt.strftime("%Y-%m-%d")
    frame["daily_return"] = frame["unit_net_value"].pct_change().fillna(0.0)
    frame["benchmark_daily_return"] = frame["benchmark_unit_net_value"].pct_change().fillna(0.0)
    frame["stock_exposure"] = (frame["market_value"] / frame["total_value"].replace(0, pd.NA)).fillna(0.0)

    state = daily_state.copy()
    state["date"] = pd.to_datetime(state["trade_date"]).dt.strftime("%Y-%m-%d")
    columns = [
        "date",
        "signal_date",
        "portfolio_state",
        "state_reason",
        "gate_value",
        "target_count",
        "target_gross_exposure",
        "expected_cash_exposure",
    ]
    available = [column for column in columns if column in state.columns]
    return frame.merge(state[available], on="date", how="left")


def build_stock_contribution(
    trades: pd.DataFrame,
    stock_positions: pd.DataFrame,
    starting_cash: float,
    portfolio_end_date: str | None = None,
) -> pd.DataFrame:
    columns = [
        "order_book_id",
        "buy_amount",
        "sell_amount",
        "transaction_cost",
        "ending_market_value",
        "pnl_contribution",
        "return_contribution",
        "trade_count",
    ]
    if trades.empty:
        return pd.DataFrame(columns=columns)

    frame = trades.copy()
    frame["gross_amount"] = frame["last_quantity"].abs() * frame["last_price"].abs()
    frame["transaction_cost"] = frame.get("transaction_cost", 0.0)
    side = frame["side"].astype(str).str.upper()
    frame["buy_amount"] = frame["gross_amount"].where(side == "BUY", 0.0)
    frame["sell_amount"] = frame["gross_amount"].where(side == "SELL", 0.0)
    frame["signed_cashflow"] = frame["sell_amount"] - frame["buy_amount"] - frame["transaction_cost"].fillna(0.0)

    grouped = (
        frame.groupby("order_book_id", as_index=False)
        .agg(
            buy_amount=("buy_amount", "sum"),
            sell_amount=("sell_amount", "sum"),
            transaction_cost=("transaction_cost", "sum"),
            signed_cashflow=("signed_cashflow", "sum"),
            trade_count=("gross_amount", "size"),
        )
        .sort_values("order_book_id")
    )

    ending = pd.DataFrame(columns=["order_book_id", "ending_market_value"])
    if not stock_positions.empty:
        positions = stock_positions.copy()
        positions["date"] = pd.to_datetime(positions["date"]).dt.strftime("%Y-%m-%d")
        last_date = (
            pd.to_datetime(portfolio_end_date).strftime("%Y-%m-%d") if portfolio_end_date else positions["date"].max()
        )
        ending = (
            positions[positions["date"] == last_date]
            .groupby("order_book_id", as_index=False)
            .agg(ending_market_value=("market_value", "sum"))
        )

    grouped = grouped.merge(ending, on="order_book_id", how="left")
    grouped["ending_market_value"] = grouped["ending_market_value"].fillna(0.0)
    grouped["pnl_contribution"] = grouped["signed_cashflow"] + grouped["ending_market_value"]
    grouped["return_contribution"] = grouped["pnl_contribution"] / starting_cash if starting_cash else 0.0
    grouped = grouped.drop(columns=["signed_cashflow"])
    return grouped.sort_values("return_contribution", ascending=False).reset_index(drop=True)[columns]


def build_validation_metrics(
    summary: dict[str, Any],
    run_metadata: dict[str, Any],
    target_metadata: dict[str, Any],
    daily_returns: pd.DataFrame,
    daily_state: pd.DataFrame,
    order_submissions: pd.DataFrame,
    trades: pd.DataFrame,
    stock_contribution: pd.DataFrame,
    turnover: pd.DataFrame | None = None,
    position_reconciliation: pd.DataFrame | None = None,
    stock_positions: pd.DataFrame | None = None,
    portfolio: pd.DataFrame | None = None,
    qlib_rqalpha_reconciliation: pd.DataFrame | None = None,
) -> dict[str, Any]:
    portfolio_state_counts = daily_state["portfolio_state"].value_counts(dropna=False).to_dict()
    order_state_counts = order_submissions["portfolio_state"].value_counts(dropna=False).to_dict()
    order_status_counts = (
        order_submissions["status"].fillna("missing_status").value_counts(dropna=False).to_dict()
        if "status" in order_submissions.columns
        else {}
    )
    exposure = daily_returns["stock_exposure"].fillna(0.0)
    invested_mask = exposure > 1e-8
    cash_mask = ~invested_mask
    annualized_returns = _float(summary.get("annualized_returns"))
    max_drawdown = abs(_float(summary.get("max_drawdown")))
    contribution_metrics = _contribution_metrics(stock_contribution)
    trade_behavior = build_trade_behavior_metrics(
        trades=trades,
        turnover=turnover,
        position_reconciliation=position_reconciliation,
        stock_positions=stock_positions,
        portfolio=portfolio,
    )
    starting_cash = _starting_cash(summary.get("starting_cash", 0.0))
    if starting_cash:
        trade_behavior["transaction_cost_drag"] = trade_behavior["total_transaction_cost"] / starting_cash

    metadata_payload = target_metadata.get("metadata", {})
    execution_assumption = run_metadata.get("execution_assumption", {})
    cost_pressure = run_metadata.get("cost_pressure", {})
    return {
        "strategy_name": run_metadata.get("strategy_name", DEFAULT_STRATEGY_NAME),
        "date_range": {
            "start_date": str(summary.get("start_date") or daily_returns["date"].min()),
            "end_date": str(summary.get("end_date") or daily_returns["date"].max()),
            "trading_days": int(len(daily_returns)),
        },
        "source_hashes": {
            "score_path": metadata_payload.get("score_path"),
            "score_sha256": metadata_payload.get("score_sha256"),
            "high_vol_gate_state_path": metadata_payload.get("high_vol_gate_state_path"),
            "high_vol_gate_state_sha256": metadata_payload.get("high_vol_gate_state_sha256"),
            "target_weights_path": run_metadata.get("target_weights_path"),
            "target_weights_sha256": run_metadata.get("target_weights_sha256"),
            "portfolio_state_path": run_metadata.get("portfolio_state_path"),
            "portfolio_state_sha256": run_metadata.get("portfolio_state_sha256"),
            "config_snapshot": run_metadata.get("config_snapshot"),
            "config_snapshot_sha256": run_metadata.get("config_snapshot_sha256"),
            "result_pickle": run_metadata.get("result_pickle"),
            "result_pickle_sha256": run_metadata.get("result_pickle_sha256"),
        },
        "execution": {
            "execution_label": execution_assumption.get("execution_label"),
            "trigger_phase": execution_assumption.get("trigger_phase"),
            "matching_type": execution_assumption.get("matching_type"),
            "is_t_plus_1": execution_assumption.get("is_t_plus_1"),
            "is_fallback": execution_assumption.get("is_fallback"),
            "benchmark": summary.get("benchmark") or summary.get("benchmark_symbol"),
        },
        "performance": {
            "total_returns": _float(summary.get("total_returns")),
            "annualized_returns": annualized_returns,
            "benchmark_total_returns": _float(summary.get("benchmark_total_returns")),
            "benchmark_annualized_returns": _float(summary.get("benchmark_annualized_returns")),
            "alpha": _float(summary.get("alpha")),
            "beta": _float(summary.get("beta")),
            "sharpe": _float(summary.get("sharpe")),
            "max_drawdown": _float(summary.get("max_drawdown")),
            "calmar": annualized_returns / max_drawdown if max_drawdown else None,
            "volatility": _float(summary.get("volatility")),
            "information_ratio": _float(summary.get("information_ratio")),
            "tracking_error": _float(summary.get("tracking_error")),
            "win_rate": _float(summary.get("win_rate")),
            "avg_daily_turnover": _float(summary.get("avg_daily_turnover")),
            "annualized_twoside_turnover": _float(summary.get("annualized_twoside_turnover")),
        },
        "cost_pressure": {
            "label": cost_pressure.get("label", "base"),
            "slippage_bps": _float(cost_pressure.get("slippage_bps")),
            "stock_commission_multiplier": _float(cost_pressure.get("stock_commission_multiplier", 1.0)),
            "tax_multiplier": _float(cost_pressure.get("tax_multiplier", 1.0)),
            "total_transaction_cost": trade_behavior["total_transaction_cost"],
            "transaction_cost_drag": trade_behavior["transaction_cost_drag"],
        },
        "trade_behavior": trade_behavior,
        "qlib_rqalpha_reconciliation": _reconciliation_metrics(qlib_rqalpha_reconciliation),
        "high_vol_acceptance": {
            "total_trading_days": int(len(daily_returns)),
            "high_vol_signal_dates": (
                int(daily_state["gate_value"].fillna(False).astype(bool).sum())
                if "gate_value" in daily_state.columns
                else None
            ),
            "actual_holding_days": int(invested_mask.sum()),
            "cash_only_dates": int(portfolio_state_counts.get("cash_only", 0)),
            "target_ready_dates": int(portfolio_state_counts.get("target_ready", 0)),
            "no_signal_dates": int(portfolio_state_counts.get("no_signal", 0)),
            "average_stock_exposure": float(exposure.mean()) if len(exposure) else 0.0,
            "invested_day_compound_return": _compound_return(daily_returns.loc[invested_mask, "daily_return"]),
            "all_sample_compound_return": _compound_return(daily_returns["daily_return"]),
            "holding_day_compound_return": _compound_return(daily_returns.loc[invested_mask, "daily_return"]),
            "cash_day_compound_return": _compound_return(daily_returns.loc[cash_mask, "daily_return"]),
            "portfolio_state_counts": portfolio_state_counts,
            "order_portfolio_state_counts": order_state_counts,
            "order_status_counts": order_status_counts,
            "order_submission_rows": int(len(order_submissions)),
            "trade_rows": int(len(trades)),
        },
        "contribution": contribution_metrics,
        "known_limitations": [
            "MVP-1 仍未接入完整 daily_status，ST、停牌、低换手过滤主要依赖 RQAlpha 执行侧和后续任务补强。",
            "本报告使用本地 q67 high-vol 代理门控，不等同于冻结归档源项目的 primary_regime=high_vol 原始状态。",
            "单票贡献按成交现金流加期末持仓市值估算，用于首验集中度检查，不替代完整组合归因模型。",
        ],
    }


def build_trade_behavior_metrics(
    trades: pd.DataFrame,
    turnover: pd.DataFrame | None = None,
    position_reconciliation: pd.DataFrame | None = None,
    stock_positions: pd.DataFrame | None = None,
    portfolio: pd.DataFrame | None = None,
) -> dict[str, Any]:
    trade_count = int(len(trades))
    buy_count = 0
    sell_count = 0
    traded_amount = 0.0
    total_transaction_cost = 0.0
    if not trades.empty:
        frame = trades.copy()
        side = frame.get("side", pd.Series(dtype=str)).astype(str).str.upper()
        buy_count = int((side == "BUY").sum())
        sell_count = int((side == "SELL").sum())
        if {"last_quantity", "last_price"}.issubset(frame.columns):
            traded_amount = float((frame["last_quantity"].abs() * frame["last_price"].abs()).sum())
        if "transaction_cost" in frame:
            total_transaction_cost = float(frame["transaction_cost"].fillna(0.0).sum())

    avg_one_way_turnover = None
    if turnover is not None and not turnover.empty and "one_way_turnover" in turnover.columns:
        avg_one_way_turnover = float(pd.to_numeric(turnover["one_way_turnover"], errors="coerce").fillna(0.0).mean())

    residual_count = 0
    max_days_since_target_zero = 0
    if position_reconciliation is not None and not position_reconciliation.empty:
        if "is_residual_position" in position_reconciliation.columns:
            residual_mask = position_reconciliation["is_residual_position"].astype(str).str.lower().isin({"true", "1"})
            residual_count = int(residual_mask.sum())
        if "days_since_target_zero" in position_reconciliation.columns:
            max_days_since_target_zero = int(
                pd.to_numeric(position_reconciliation["days_since_target_zero"], errors="coerce").fillna(0).max()
            )

    avg_holding_days = None
    max_single_position_weight = None
    avg_single_position_weight = None
    if stock_positions is not None and portfolio is not None and not stock_positions.empty and not portfolio.empty:
        position_frame = stock_positions.copy()
        portfolio_frame = portfolio.copy()
        if {"date", "order_book_id", "market_value"}.issubset(position_frame.columns) and {
            "date",
            "total_value",
        }.issubset(portfolio_frame.columns):
            position_frame["date"] = pd.to_datetime(position_frame["date"]).dt.strftime("%Y-%m-%d")
            portfolio_frame["date"] = pd.to_datetime(portfolio_frame["date"]).dt.strftime("%Y-%m-%d")
            total_value_by_date = dict(zip(portfolio_frame["date"], portfolio_frame["total_value"]))
            position_frame["actual_position_weight"] = position_frame.apply(
                lambda row: float(row["market_value"]) / float(total_value_by_date.get(row["date"], 0.0) or 1.0),
                axis=1,
            )
            positive_positions = position_frame[position_frame["market_value"].fillna(0.0) > 0.0]
            if not positive_positions.empty:
                holding_days = positive_positions.groupby("order_book_id")["date"].nunique()
                avg_holding_days = float(holding_days.mean())
                max_single_position_weight = float(positive_positions["actual_position_weight"].max())
                avg_single_position_weight = float(positive_positions["actual_position_weight"].mean())

    return {
        "trade_count": trade_count,
        "buy_count": buy_count,
        "sell_count": sell_count,
        "traded_amount": traded_amount,
        "total_transaction_cost": total_transaction_cost,
        "transaction_cost_drag": None,
        "avg_one_way_turnover": avg_one_way_turnover,
        "avg_holding_days": avg_holding_days,
        "max_single_position_weight": max_single_position_weight,
        "avg_single_position_weight": avg_single_position_weight,
        "residual_position_rows": residual_count,
        "max_days_since_target_zero": max_days_since_target_zero,
    }


def build_qlib_rqalpha_reconciliation(
    qlib_daily_returns: pd.DataFrame,
    rqalpha_daily_returns: pd.DataFrame,
    qlib_turnover: pd.DataFrame | None = None,
    rqalpha_turnover: pd.DataFrame | None = None,
    diff_threshold: float = 0.01,
) -> pd.DataFrame:
    qlib = qlib_daily_returns.copy()
    rqalpha = rqalpha_daily_returns.copy()
    qlib["date"] = pd.to_datetime(qlib["date"]).dt.strftime("%Y-%m-%d")
    rqalpha["date"] = pd.to_datetime(rqalpha["date"]).dt.strftime("%Y-%m-%d")
    qlib_return_col = "qlib_return" if "qlib_return" in qlib.columns else "daily_return"
    rqalpha_return_col = "rqalpha_return" if "rqalpha_return" in rqalpha.columns else "daily_return"
    result = (
        qlib[["date", qlib_return_col]]
        .rename(columns={qlib_return_col: "qlib_return"})
        .merge(
            rqalpha[["date", rqalpha_return_col]].rename(columns={rqalpha_return_col: "rqalpha_return"}),
            on="date",
            how="outer",
        )
    )
    result["return_diff"] = result["rqalpha_return"].fillna(0.0) - result["qlib_return"].fillna(0.0)
    if qlib_turnover is not None and not qlib_turnover.empty:
        qlib_turnover = qlib_turnover.copy()
        qlib_turnover["date"] = pd.to_datetime(qlib_turnover["date"]).dt.strftime("%Y-%m-%d")
        result = result.merge(
            qlib_turnover[["date", "one_way_turnover"]].rename(columns={"one_way_turnover": "qlib_turnover"}),
            on="date",
            how="left",
        )
    if rqalpha_turnover is not None and not rqalpha_turnover.empty:
        rqalpha_turnover = rqalpha_turnover.copy()
        rqalpha_turnover["date"] = pd.to_datetime(rqalpha_turnover["date"]).dt.strftime("%Y-%m-%d")
        result = result.merge(
            rqalpha_turnover[["date", "one_way_turnover"]].rename(columns={"one_way_turnover": "rqalpha_turnover"}),
            on="date",
            how="left",
        )
    result["diff_flag"] = result["return_diff"].abs() > diff_threshold
    result["diagnosis_hint"] = result["diff_flag"].map(
        {True: "检查日期对齐、撮合类型、代码映射、数据覆盖、可交易过滤、目标权重和成本假设。", False: ""}
    )
    return result.sort_values("date").reset_index(drop=True)


def _reconciliation_metrics(reconciliation: pd.DataFrame | None) -> dict[str, Any]:
    if reconciliation is None or reconciliation.empty:
        return {
            "available": False,
            "row_count": 0,
            "diff_flag_count": 0,
            "max_abs_return_diff": None,
            "diagnosis_hints": [],
        }
    diff_flag = reconciliation["diff_flag"].astype(bool) if "diff_flag" in reconciliation else pd.Series(dtype=bool)
    hints = []
    if "diagnosis_hint" in reconciliation:
        hints = sorted({str(value) for value in reconciliation["diagnosis_hint"].dropna() if str(value)})
    return {
        "available": True,
        "row_count": int(len(reconciliation)),
        "diff_flag_count": int(diff_flag.sum()) if len(diff_flag) else 0,
        "max_abs_return_diff": (
            float(reconciliation["return_diff"].abs().max()) if "return_diff" in reconciliation else None
        ),
        "diagnosis_hints": hints,
    }


def create_review_archive(
    output_path: str | Path,
    include_paths: list[str | Path],
    root_dir: str | Path = ".",
) -> ReviewArchiveResult:
    root = Path(root_dir).resolve()
    archive = Path(output_path)
    archive.parent.mkdir(parents=True, exist_ok=True)
    included: list[str] = []
    archive_resolved = archive.resolve()
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as zip_file:
        for item in include_paths:
            path = Path(item)
            if not path.exists():
                continue
            paths = sorted(path.rglob("*")) if path.is_dir() else [path]
            for file_path in paths:
                if (
                    not file_path.is_file()
                    or file_path.resolve() == archive_resolved
                    or _is_large_or_generated_source(file_path)
                ):
                    continue
                arcname = (
                    str(file_path.resolve().relative_to(root))
                    if file_path.resolve().is_relative_to(root)
                    else file_path.name
                )
                zip_file.write(file_path, arcname)
                included.append(arcname)
    return ReviewArchiveResult(str(archive), tuple(included))


def _write_daily_returns_chart(daily_returns: pd.DataFrame, output_path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    frame = daily_returns.copy()
    frame["date"] = pd.to_datetime(frame["date"])
    frame["cum_return"] = (1.0 + frame["daily_return"].fillna(0.0)).cumprod() - 1.0
    frame["benchmark_cum_return"] = (1.0 + frame["benchmark_daily_return"].fillna(0.0)).cumprod() - 1.0
    fig, ax = plt.subplots(figsize=(8, 4), dpi=120)
    ax.plot(frame["date"], frame["cum_return"], label="strategy", linewidth=1.6)
    ax.plot(frame["date"], frame["benchmark_cum_return"], label="benchmark", linewidth=1.2)
    ax.set_title("Cumulative Return")
    ax.set_xlabel("date")
    ax.set_ylabel("return")
    ax.legend(loc="best")
    ax.grid(True, alpha=0.25)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(output_path)
    plt.close(fig)


def render_markdown_report(strategy_name: str, metrics: dict[str, Any]) -> str:
    date_range = metrics["date_range"]
    performance = metrics["performance"]
    acceptance = metrics["high_vol_acceptance"]
    execution = metrics["execution"]
    contribution = metrics["contribution"]
    trade_behavior = metrics["trade_behavior"]
    reconciliation = metrics.get("qlib_rqalpha_reconciliation", {})
    source_hashes = metrics["source_hashes"]
    limitations = "\n".join(f"- {item}" for item in metrics["known_limitations"])
    reconciliation_section = ""
    if reconciliation.get("available"):
        reconciliation_section = f"""
## Qlib/RQAlpha 对账

| 项目 | 数值 |
| --- | ---: |
| 对账日期数 | {reconciliation['row_count']} |
| 差异超阈值日期数 | {reconciliation['diff_flag_count']} |
| 最大绝对日收益差 | {_pct(reconciliation['max_abs_return_diff'])} |
"""
    return f"""# {strategy_name} 首次验证报告

## 结论

- 已完成冻结 score 到 Top5 hold5 目标权重，再到 RQAlpha `open_auction` 回测的 MVP-1 首次验证。
- 回测区间：{date_range['start_date']} 至 {date_range['end_date']}，交易日数：{date_range['trading_days']}。
- 执行协议：`{execution['execution_label']}`，触发阶段 `{execution['trigger_phase']}`，撮合 `{execution['matching_type']}`，T+1：{execution['is_t_plus_1']}，回退：{execution['is_fallback']}。

## 核心指标

| 指标 | 数值 |
| --- | ---: |
| 总收益 | {_pct(performance['total_returns'])} |
| 年化收益 | {_pct(performance['annualized_returns'])} |
| 基准总收益 | {_pct(performance['benchmark_total_returns'])} |
| 基准年化收益 | {_pct(performance['benchmark_annualized_returns'])} |
| Alpha | {_num(performance['alpha'])} |
| Beta | {_num(performance['beta'])} |
| Sharpe | {_num(performance['sharpe'])} |
| MaxDD | {_pct(performance['max_drawdown'])} |
| Calmar | {_num(performance['calmar'])} |
| 波动率 | {_pct(performance['volatility'])} |
| IR | {_num(performance['information_ratio'])} |
| 跟踪误差 | {_pct(performance['tracking_error'])} |
| 日均换手 | {_pct(performance['avg_daily_turnover'])} |
| 成本压力标签 | {metrics['cost_pressure']['label']} |
| 总交易成本 | {_num(metrics['cost_pressure']['total_transaction_cost'])} |
| 成本拖累 | {_pct(metrics['cost_pressure']['transaction_cost_drag'])} |
| 交易笔数 | {trade_behavior['trade_count']} |
| 买入笔数 | {trade_behavior['buy_count']} |
| 卖出笔数 | {trade_behavior['sell_count']} |
| 单边日均换手 | {_pct(trade_behavior['avg_one_way_turnover'])} |
| 平均持有天数 | {_num(trade_behavior['avg_holding_days'])} |
| 最大单票实际权重 | {_pct(trade_behavior['max_single_position_weight'])} |
| 残留持仓行数 | {trade_behavior['residual_position_rows']} |

## High-Vol 首验口径

| 项目 | 数值 |
| --- | ---: |
| 总交易日数 | {acceptance['total_trading_days']} |
| high-vol 信号日数 | {acceptance['high_vol_signal_dates']} |
| 实际持仓日数 | {acceptance['actual_holding_days']} |
| cash-only 日期数 | {acceptance['cash_only_dates']} |
| target-ready 日期数 | {acceptance['target_ready_dates']} |
| no-signal 日期数 | {acceptance['no_signal_dates']} |
| 平均股票暴露 | {_pct(acceptance['average_stock_exposure'])} |
| 投资日复合收益 | {_pct(acceptance['invested_day_compound_return'])} |
| 全样本复合收益 | {_pct(acceptance['all_sample_compound_return'])} |
| 持仓日复合收益 | {_pct(acceptance['holding_day_compound_return'])} |
| 现金日复合收益 | {_pct(acceptance['cash_day_compound_return'])} |
| 订单审计行数 | {acceptance['order_submission_rows']} |
| 成交行数 | {acceptance['trade_rows']} |

## 单票贡献集中度

| 项目 | 数值 |
| --- | ---: |
| Top1 收益贡献 | {_pct(contribution['top1_return_contribution'])} |
| Top5 收益贡献 | {_pct(contribution['top5_return_contribution'])} |
| Top1 绝对贡献集中度 | {_pct(contribution['top1_abs_concentration'])} |
| Top5 绝对贡献集中度 | {_pct(contribution['top5_abs_concentration'])} |

Top1 贡献证券：`{contribution['top1_order_book_id']}`

{reconciliation_section}

## 哈希与来源

| 产物 | 路径 | sha256 |
| --- | --- | --- |
| score | `{source_hashes['score_path']}` | `{source_hashes['score_sha256']}` |
| high-vol gate | `{source_hashes['high_vol_gate_state_path']}` | `{source_hashes['high_vol_gate_state_sha256']}` |
| target_weights | `{source_hashes['target_weights_path']}` | `{source_hashes['target_weights_sha256']}` |
| portfolio_state | `{source_hashes['portfolio_state_path']}` | `{source_hashes['portfolio_state_sha256']}` |
| RQAlpha config | `{source_hashes['config_snapshot']}` | `{source_hashes['config_snapshot_sha256']}` |
| RQAlpha result pickle | `{source_hashes['result_pickle']}` | `{source_hashes['result_pickle_sha256']}` |

## 风险与例外

{limitations}
"""


def _contribution_metrics(stock_contribution: pd.DataFrame) -> dict[str, Any]:
    if stock_contribution.empty:
        return {
            "top1_order_book_id": None,
            "top1_return_contribution": 0.0,
            "top5_return_contribution": 0.0,
            "top1_abs_concentration": 0.0,
            "top5_abs_concentration": 0.0,
        }
    positive = stock_contribution.sort_values("return_contribution", ascending=False)
    abs_contribution = stock_contribution.assign(abs_pnl=stock_contribution["pnl_contribution"].abs()).sort_values(
        "abs_pnl", ascending=False
    )
    abs_total = abs_contribution["abs_pnl"].sum()
    return {
        "top1_order_book_id": str(positive.iloc[0]["order_book_id"]),
        "top1_return_contribution": float(positive.iloc[0]["return_contribution"]),
        "top5_return_contribution": float(positive.head(5)["return_contribution"].sum()),
        "top1_abs_concentration": float(abs_contribution.head(1)["abs_pnl"].sum() / abs_total) if abs_total else 0.0,
        "top5_abs_concentration": float(abs_contribution.head(5)["abs_pnl"].sum() / abs_total) if abs_total else 0.0,
    }


def _compound_return(series: pd.Series) -> float:
    if series.empty:
        return 0.0
    return float((1.0 + series.fillna(0.0)).prod() - 1.0)


def _float(value: Any) -> float:
    if value is None:
        return 0.0
    return float(value)


def _starting_cash(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return 0.0
    total = 0.0
    parsed = False
    for part in text.split(","):
        token = part.split(":", 1)[-1].strip()
        try:
            total += float(token)
            parsed = True
        except ValueError:
            continue
    return total if parsed else 0.0


def _read_optional_csv(path: Path) -> pd.DataFrame | None:
    return pd.read_csv(path) if path.exists() else None


def _is_large_or_generated_source(path: Path) -> bool:
    ignored_suffixes = {".pkl", ".pickle", ".h5", ".bin", ".npy", ".zip"}
    ignored_parts = {".venv", "__pycache__", ".pytest_cache"}
    max_review_file_size = 25 * 1024 * 1024
    return (
        path.suffix in ignored_suffixes
        or any(part in ignored_parts for part in path.parts)
        or path.stat().st_size > max_review_file_size
    )


def _pct(value: Any) -> str:
    if value is None:
        return "N/A"
    return f"{float(value):.2%}"


def _num(value: Any) -> str:
    if value is None:
        return "N/A"
    return f"{float(value):.4f}"
