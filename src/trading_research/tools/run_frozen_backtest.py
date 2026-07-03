from __future__ import annotations

import argparse
import json
import pickle
from pathlib import Path
from typing import Any

import pandas as pd
from pandas.errors import EmptyDataError
import yaml

from trading_research.rqalpha_strategy.execution_gate import (
    validate_execution_assumption_fields,
    validate_main_backtest_gate,
)
from trading_research.rqalpha_strategy.qlib_target_weight import load_target_plan, make_strategy_callbacks
from trading_research.utils.hashing import sha256_file


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="运行冻结 high-vol Top5 hold5 RQAlpha 主回测。")
    parser.add_argument(
        "--target-weights",
        default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/portfolio/target_weights.parquet",
    )
    parser.add_argument(
        "--portfolio-state",
        default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/portfolio/portfolio_state.parquet",
    )
    parser.add_argument("--execution-assumption", default="artifacts/execution_spike/execution_assumption.yml")
    parser.add_argument("--bundle-dir", default="/Users/liuyuan/.rqalpha/bundle")
    parser.add_argument("--output-dir", default="artifacts/backtests/frozen-alpha-high-vol-v1-csi300-csi500-hold5")
    parser.add_argument("--benchmark", default="000300.XSHG")
    parser.add_argument("--initial-cash", type=float, default=1_000_000.0)
    parser.add_argument("--slippage-bps", type=float, default=0.0, help="PriceRatioSlippage 滑点，单位 bp。")
    parser.add_argument("--stock-commission-multiplier", type=float, default=1.0)
    parser.add_argument("--tax-multiplier", type=float, default=1.0)
    parser.add_argument("--cost-pressure-label", default="base")
    parser.add_argument("--log-level", default="error")
    parser.add_argument("--progress-log-interval", type=int, default=50, help="写入元数据的进度观测间隔，单位交易日。")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    assumption = yaml.safe_load(Path(args.execution_assumption).read_text(encoding="utf-8"))
    assumption_check = validate_execution_assumption_fields(assumption)
    gate_check = validate_main_backtest_gate(True, args.execution_assumption)
    if not assumption_check.ok:
        raise SystemExit(f"execution_assumption_invalid:{assumption_check.reason}:{assumption_check.missing_fields}")
    if not gate_check.ok:
        raise SystemExit(f"execution_gate_failed:{gate_check.reason}")

    plan = load_target_plan(args.target_weights, args.portfolio_state)
    audit_store: dict[str, list[dict[str, Any]]] = {}
    init, open_auction = make_strategy_callbacks(args.target_weights, args.portfolio_state, audit_store)

    from rqalpha import run_func

    config = build_rqalpha_config(plan, assumption, args)
    config_path = output_dir / "rqalpha_config_snapshot.yml"
    config_path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")

    result = run_func(config=config, init=init, open_auction=open_auction)
    result_pickle = output_dir / "rqalpha_result.pkl"
    with result_pickle.open("wb") as stream:
        pickle.dump(result, stream)

    exported = export_rqalpha_result(result, audit_store, output_dir)
    metadata = {
        "strategy_name": "frozen-alpha-high-vol-v1-csi300-csi500-hold5",
        "cost_pressure": {
            "label": args.cost_pressure_label,
            "slippage_bps": args.slippage_bps,
            "stock_commission_multiplier": args.stock_commission_multiplier,
            "tax_multiplier": args.tax_multiplier,
            "rqalpha_config_keys": {
                "slippage": "mod.sys_simulation.slippage",
                "stock_commission_multiplier": "mod.sys_transaction_cost.stock_commission_multiplier",
                "tax_multiplier": "mod.sys_transaction_cost.tax_multiplier",
            },
        },
        "execution_assumption": assumption,
        "progress_logging": {
            "enabled": True,
            "log_level": args.log_level,
            "log_interval_trading_days": args.progress_log_interval,
            "start_date": plan.start_date,
            "end_date": plan.end_date,
        },
        "target_weights_path": args.target_weights,
        "target_weights_sha256": sha256_file(args.target_weights),
        "portfolio_state_path": args.portfolio_state,
        "portfolio_state_sha256": sha256_file(args.portfolio_state),
        "result_pickle": str(result_pickle),
        "result_pickle_sha256": sha256_file(result_pickle),
        "config_snapshot": str(config_path),
        "config_snapshot_sha256": sha256_file(config_path),
        "exported": exported,
    }
    metadata_path = output_dir / "metadata.yml"
    metadata_path.write_text(yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(
        json.dumps(
            {"output_dir": str(output_dir), "metadata": str(metadata_path), "exported": exported},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_rqalpha_config(plan: Any, assumption: dict[str, Any], args: Any) -> dict[str, Any]:
    return {
        "base": {
            "start_date": plan.start_date,
            "end_date": plan.end_date,
            "frequency": assumption["frequency"],
            "accounts": {"stock": args.initial_cash},
            "data_bundle_path": args.bundle_dir,
            "capital_gain_tax_rate": 0,
        },
        "extra": {"log_level": args.log_level},
        "mod": {
            "sys_simulation": {
                "matching_type": assumption["matching_type"],
                "slippage_model": "PriceRatioSlippage",
                "slippage": args.slippage_bps / 10000.0,
            },
            "sys_transaction_cost": {
                "stock_commission_multiplier": args.stock_commission_multiplier,
                "tax_multiplier": args.tax_multiplier,
            },
            "sys_analyser": {
                "enabled": True,
                "record": True,
                "plot": False,
                "benchmark": args.benchmark,
            },
        },
    }


def export_rqalpha_result(
    result: Any, audit_store: dict[str, list[dict[str, Any]]], output_dir: Path
) -> dict[str, str]:
    exported: dict[str, str] = {}
    analyser = result.get("sys_analyser", {}) if isinstance(result, dict) else {}
    if isinstance(analyser, dict):
        for key, value in analyser.items():
            if isinstance(value, pd.DataFrame):
                path = output_dir / f"{key}.csv"
                value.to_csv(path)
                exported[key] = str(path)
                parquet_path = output_dir / f"{key}.parquet"
                value.to_parquet(parquet_path, index=True)
                exported[f"{key}_parquet"] = str(parquet_path)
            elif isinstance(value, pd.Series):
                path = output_dir / f"{key}.json"
                path.write_text(value.to_json(force_ascii=False, indent=2) + "\n", encoding="utf-8")
                exported[key] = str(path)
            elif isinstance(value, dict):
                path = output_dir / f"{key}.json"
                path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
                exported[key] = str(path)

    for key, rows in audit_store.items():
        frame = pd.DataFrame(rows)
        path = output_dir / f"{key}.csv"
        frame.to_csv(path, index=False)
        exported[key] = str(path)
        parquet_path = output_dir / f"{key}.parquet"
        frame.to_parquet(parquet_path, index=False)
        exported[f"{key}_parquet"] = str(parquet_path)

    turnover_path = export_turnover_frame(output_dir)
    if turnover_path is not None:
        exported["turnover"] = str(turnover_path)
    reconciliation_path = export_position_reconciliation(output_dir)
    if reconciliation_path is not None:
        exported["position_reconciliation"] = str(reconciliation_path)
        parquet_path = reconciliation_path.with_suffix(".parquet")
        if parquet_path.exists():
            exported["position_reconciliation_parquet"] = str(parquet_path)
    return exported


def export_turnover_frame(output_dir: Path) -> Path | None:
    trades_path = output_dir / "trades.csv"
    portfolio_path = output_dir / "portfolio.csv"
    if not trades_path.exists() or not portfolio_path.exists():
        return None

    portfolio = pd.read_csv(portfolio_path)
    if "date" not in portfolio.columns or "total_value" not in portfolio.columns:
        return None
    base = portfolio[["date", "total_value"]].copy()
    base["date"] = pd.to_datetime(base["date"]).dt.strftime("%Y-%m-%d")

    trades = pd.read_csv(trades_path)
    if trades.empty:
        daily = pd.DataFrame({"date": base["date"], "trade_count": 0, "traded_amount": 0.0})
    else:
        date_column = "trading_datetime" if "trading_datetime" in trades.columns else "datetime"
        required = {date_column, "last_quantity", "last_price"}
        if not required.issubset(trades.columns):
            return None
        trades = trades.copy()
        trades["date"] = pd.to_datetime(trades[date_column]).dt.strftime("%Y-%m-%d")
        trades["traded_amount"] = trades["last_quantity"].abs() * trades["last_price"].abs()
        daily = (
            trades.groupby("date", as_index=False)
            .agg(trade_count=("traded_amount", "size"), traded_amount=("traded_amount", "sum"))
            .sort_values("date")
        )

    turnover = base.merge(daily, on="date", how="left")
    turnover["trade_count"] = turnover["trade_count"].fillna(0).astype(int)
    turnover["traded_amount"] = turnover["traded_amount"].fillna(0.0)
    turnover["one_way_turnover"] = turnover["traded_amount"] / turnover["total_value"].replace(0, pd.NA)
    turnover_path = output_dir / "turnover.csv"
    turnover.to_csv(turnover_path, index=False)
    return turnover_path


def export_position_reconciliation(output_dir: Path, tolerance: float = 1e-8) -> Path | None:
    daily_state_path = output_dir / "daily_state.csv"
    order_requests_path = output_dir / "order_requests.csv"
    stock_positions_path = output_dir / "stock_positions.csv"
    portfolio_path = output_dir / "portfolio.csv"
    if not daily_state_path.exists() or not stock_positions_path.exists() or not portfolio_path.exists():
        return None

    daily_state = _read_csv_or_empty(daily_state_path)
    portfolio = _read_csv_or_empty(portfolio_path)
    positions = _read_csv_or_empty(stock_positions_path)
    requests = _read_csv_or_empty(order_requests_path) if order_requests_path.exists() else pd.DataFrame()
    if "trade_date" not in daily_state.columns or "date" not in portfolio.columns:
        return None

    daily_state = daily_state.copy()
    daily_state["trade_date"] = pd.to_datetime(daily_state["trade_date"]).dt.strftime("%Y-%m-%d")
    portfolio = portfolio.copy()
    portfolio["date"] = pd.to_datetime(portfolio["date"]).dt.strftime("%Y-%m-%d")
    total_value_by_date = dict(zip(portfolio["date"], portfolio["total_value"]))

    positions_by_date: dict[str, pd.DataFrame] = {}
    if not positions.empty and {"date", "order_book_id", "market_value"}.issubset(positions.columns):
        positions = positions.copy()
        positions["date"] = pd.to_datetime(positions["date"]).dt.strftime("%Y-%m-%d")
        positions_by_date = {date: group.copy() for date, group in positions.groupby("date")}

    target_by_date: dict[str, dict[str, float]] = {}
    signal_by_date: dict[str, str | None] = {}
    if not requests.empty and {"trade_date", "order_book_id", "target_weight"}.issubset(requests.columns):
        requests = requests.copy()
        requests["trade_date"] = pd.to_datetime(requests["trade_date"]).dt.strftime("%Y-%m-%d")
        for trade_date, group in requests[requests["order_book_id"] != "__CASH_ONLY__"].groupby("trade_date"):
            target_by_date[str(trade_date)] = {
                str(row["order_book_id"]): float(row["target_weight"]) for _, row in group.iterrows()
            }
            signal_by_date[str(trade_date)] = str(group["signal_date"].iloc[0]) if "signal_date" in group else None

    residual_days: dict[str, int] = {}
    rows: list[dict[str, object]] = []
    for _, state in daily_state.sort_values("trade_date").iterrows():
        trade_date = str(state["trade_date"])
        portfolio_state = str(state.get("portfolio_state"))
        target = dict(target_by_date.get(trade_date, {}))
        position_frame = positions_by_date.get(trade_date, pd.DataFrame())
        actual_weights: dict[str, float] = {}
        if not position_frame.empty:
            total_value = float(total_value_by_date.get(trade_date, 0.0) or 0.0)
            for _, position in position_frame.iterrows():
                order_book_id = str(position["order_book_id"])
                market_value = float(position.get("market_value", 0.0) or 0.0)
                actual_weights[order_book_id] = market_value / total_value if total_value else 0.0

        if portfolio_state in {"cash_only", "forced_liquidation"}:
            target.update({order_book_id: 0.0 for order_book_id in actual_weights})

        for order_book_id in sorted(set(target) | set(actual_weights)):
            target_weight = float(target.get(order_book_id, 0.0))
            actual_weight = float(actual_weights.get(order_book_id, 0.0))
            deviation = actual_weight - target_weight
            is_residual = target_weight <= tolerance and actual_weight > tolerance
            if is_residual:
                residual_days[order_book_id] = residual_days.get(order_book_id, 0) + 1
            else:
                residual_days.pop(order_book_id, None)
            rows.append(
                {
                    "trade_date": trade_date,
                    "signal_date": signal_by_date.get(trade_date) or state.get("signal_date"),
                    "order_book_id": order_book_id,
                    "portfolio_state": portfolio_state,
                    "target_weight": target_weight,
                    "actual_position_weight": actual_weight,
                    "position_deviation": deviation,
                    "is_residual_position": is_residual,
                    "residual_reason": str(state.get("state_reason")) if is_residual else "",
                    "days_since_target_zero": residual_days.get(order_book_id, 0) if is_residual else 0,
                    "retry_sell_flag": bool(is_residual),
                }
            )

    path = output_dir / "position_reconciliation.csv"
    frame = pd.DataFrame(rows)
    frame.to_csv(path, index=False)
    frame.to_parquet(path.with_suffix(".parquet"), index=False)
    return path


def _read_csv_or_empty(path: Path) -> pd.DataFrame:
    try:
        return pd.read_csv(path)
    except EmptyDataError:
        return pd.DataFrame()


if __name__ == "__main__":
    raise SystemExit(main())
