from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from trading_research.bridge.target_portfolio import (
    raise_if_invalid,
    validate_target_portfolio,
    write_target_portfolio_outputs,
)
from trading_research.data_pipeline.calendar import TradingCalendar
from trading_research.data_pipeline.instruments import InstrumentMappingError, qlib_to_rqalpha_code
from trading_research.utils.hashing import sha256_file


class FrozenTop5BuildError(ValueError):
    pass


@dataclass(frozen=True)
class Hold5Rule:
    holding_period_unit: str = "trading_day"
    rebalance_signal_policy: str = "use_signal_date_gate"
    entry_policy: str = "next_trade_date_top5_equal_weight"
    exit_policy: str = "cash_only_when_non_high_vol_or_forced_liquidation"
    overlap_policy: str = "no_lot_overlap_first_validation"
    rebalance_policy: str = "hold5_as_rebalance_interval"
    weight_policy: str = "equal_weight_long_only"
    gate_priority: str = "gate_over_hold_interval"
    note: str = "首验将 hold=5 解释为调仓间隔，不建模逐笔 lot 生命周期；非 high-vol signal_date 优先生成现金/清仓状态。"


@dataclass(frozen=True)
class FrozenTop5Config:
    portfolio_version: str = "frozen-alpha-high-vol-v1-csi300-csi500-hold5"
    topk: int = 5
    holding_period: int = 5
    max_gross_exposure: float = 1.0
    min_listed_days: int = 0
    min_turnover: float | None = None
    model_version: str = "gen_003_018_6b83555d"
    gate_source: str = "local_q67_market_equal_weight_trailing_volatility_proxy"


@dataclass(frozen=True)
class FrozenTop5BuildResult:
    clean_score_path: str
    bridge_audit_path: str
    candidate_selection_path: str
    target_weights_path: str
    portfolio_state_path: str
    metadata_path: str
    clean_score_rows: int
    target_weight_rows: int
    portfolio_state_rows: int
    rebalance_count: int
    cash_only_count: int
    no_signal_count: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def build_frozen_top5_hold5_portfolio(
    score_path: str | Path,
    high_vol_gate_state_path: str | Path,
    rqalpha_coverage_report_path: str | Path,
    calendar_path: str | Path,
    output_dir: str | Path,
    config: FrozenTop5Config | None = None,
    daily_status_path: str | Path | None = None,
) -> FrozenTop5BuildResult:
    cfg = config or FrozenTop5Config()
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)

    score = pd.read_parquet(score_path)
    gate_state = pd.read_csv(high_vol_gate_state_path)
    coverage = pd.read_csv(rqalpha_coverage_report_path)
    calendar = TradingCalendar.from_dates(_read_calendar_dates(calendar_path))
    daily_status = (
        pd.read_parquet(daily_status_path)
        if daily_status_path and Path(daily_status_path).suffix == ".parquet"
        else (pd.read_csv(daily_status_path) if daily_status_path else None)
    )

    clean_score, bridge_audit = clean_scores_for_mvp(score, coverage, calendar, cfg, daily_status=daily_status)
    target_weights, portfolio_state, candidate_selection = build_targets_from_clean_scores(
        clean_score, gate_state, calendar, cfg
    )

    issues = validate_target_portfolio(
        target_weights=target_weights,
        portfolio_state=portfolio_state,
        calendar=calendar,
        max_gross_exposure=cfg.max_gross_exposure,
        max_single_weight=cfg.max_gross_exposure / cfg.topk,
    )
    raise_if_invalid(issues)

    clean_score_path = output / "clean_score.parquet"
    audit_path = output / "bridge_audit.csv"
    candidate_path = output / "candidate_selection.parquet"
    clean_score.to_parquet(clean_score_path, index=False)
    bridge_audit.to_csv(audit_path, index=False)
    candidate_selection.to_parquet(candidate_path, index=False)

    write_result = write_target_portfolio_outputs(
        target_weights=target_weights,
        portfolio_state=portfolio_state,
        output_dir=output,
        portfolio_version=cfg.portfolio_version,
        metadata={
            "topk": cfg.topk,
            "holding_period": cfg.holding_period,
            "hold5_rule": asdict(Hold5Rule()),
            "score_path": str(score_path),
            "score_sha256": sha256_file(score_path),
            "high_vol_gate_state_path": str(high_vol_gate_state_path),
            "high_vol_gate_state_sha256": sha256_file(high_vol_gate_state_path),
            "rqalpha_coverage_report_path": str(rqalpha_coverage_report_path),
            "rqalpha_coverage_report_sha256": sha256_file(rqalpha_coverage_report_path),
            "daily_status_path": str(daily_status_path) if daily_status_path else None,
            "daily_status_sha256": sha256_file(daily_status_path) if daily_status_path else None,
            "clean_score_path": str(clean_score_path),
            "clean_score_sha256": sha256_file(clean_score_path),
            "candidate_selection_path": str(candidate_path),
            "candidate_selection_sha256": sha256_file(candidate_path),
            "bridge_audit_path": str(audit_path),
            "bridge_audit_sha256": sha256_file(audit_path),
        },
    )

    result = FrozenTop5BuildResult(
        clean_score_path=str(clean_score_path),
        bridge_audit_path=str(audit_path),
        candidate_selection_path=str(candidate_path),
        target_weights_path=write_result.target_weights_path,
        portfolio_state_path=write_result.portfolio_state_path,
        metadata_path=write_result.metadata_path,
        clean_score_rows=int(len(clean_score)),
        target_weight_rows=int(len(target_weights)),
        portfolio_state_rows=int(len(portfolio_state)),
        rebalance_count=int((portfolio_state["portfolio_state"] == "target_ready").sum()),
        cash_only_count=int((portfolio_state["portfolio_state"] == "cash_only").sum()),
        no_signal_count=int((portfolio_state["portfolio_state"] == "no_signal").sum()),
    )
    result_path = output / "frozen_top5_build_result.json"
    result_path.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def clean_scores_for_mvp(
    score: pd.DataFrame,
    coverage: pd.DataFrame,
    calendar: TradingCalendar,
    config: FrozenTop5Config,
    daily_status: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    frame = score[["signal_date", "qlib_code", "score", "model_version"]].copy()
    frame["signal_date"] = pd.to_datetime(frame["signal_date"]).dt.strftime("%Y-%m-%d")
    frame["raw_score"] = pd.to_numeric(frame["score"], errors="coerce")
    frame["filter_reason"] = ""

    frame.loc[
        ~frame["raw_score"].map(lambda value: math.isfinite(float(value)) if pd.notna(value) else False),
        "filter_reason",
    ] = "invalid_score"

    frame["calendar_valid"] = frame["signal_date"].map(calendar.contains)
    frame.loc[~frame["calendar_valid"], "filter_reason"] = _append_reason(
        frame.loc[~frame["calendar_valid"], "filter_reason"], "invalid_signal_date"
    )

    rqalpha_codes: list[str | None] = []
    mapping_reasons: list[str] = []
    for qlib_code in frame["qlib_code"].astype(str):
        try:
            rqalpha_codes.append(qlib_to_rqalpha_code(qlib_code))
            mapping_reasons.append("")
        except InstrumentMappingError as exc:
            rqalpha_codes.append(None)
            mapping_reasons.append(f"unmapped_code:{exc}")
    frame["rqalpha_code"] = rqalpha_codes
    frame.loc[[bool(reason) for reason in mapping_reasons], "filter_reason"] = _append_reason(
        frame.loc[[bool(reason) for reason in mapping_reasons], "filter_reason"], "unmapped_code"
    )

    coverage_cols = [
        "qlib_code",
        "rqalpha_code",
        "in_rqalpha_bundle",
        "has_price_data_start",
        "has_price_data_end",
    ]
    frame = frame.merge(coverage[coverage_cols], on=["qlib_code", "rqalpha_code"], how="left")
    frame = _merge_daily_status(frame, daily_status)
    frame["in_rqalpha_bundle"] = frame["in_rqalpha_bundle"].fillna(False).astype(bool)
    missing_bundle = ~frame["in_rqalpha_bundle"]
    frame.loc[missing_bundle, "filter_reason"] = _append_reason(
        frame.loc[missing_bundle, "filter_reason"], "not_in_rqalpha_bundle"
    )

    price_start = pd.to_datetime(frame["has_price_data_start"], errors="coerce").dt.strftime("%Y-%m-%d")
    price_end = pd.to_datetime(frame["has_price_data_end"], errors="coerce").dt.strftime("%Y-%m-%d")
    before_price = price_start.notna() & (frame["signal_date"] < price_start)
    after_price = price_end.notna() & (frame["signal_date"] > price_end)
    frame.loc[before_price, "filter_reason"] = _append_reason(
        frame.loc[before_price, "filter_reason"], "before_list_or_price_start"
    )
    frame.loc[after_price, "filter_reason"] = _append_reason(frame.loc[after_price, "filter_reason"], "after_price_end")

    if "listed_days" in frame and config.min_listed_days > 0:
        listed_days = pd.to_numeric(frame["listed_days"], errors="coerce")
        too_new = listed_days.notna() & (listed_days < config.min_listed_days)
        frame.loc[too_new, "filter_reason"] = _append_reason(
            frame.loc[too_new, "filter_reason"], "listed_days_below_min"
        )

    if "daily_status_available" in frame:
        missing_status = ~frame["daily_status_available"].fillna(False).astype(bool)
        frame.loc[missing_status, "filter_reason"] = _append_reason(
            frame.loc[missing_status, "filter_reason"], "missing_daily_status"
        )

    if "is_st" in frame:
        is_st = frame["is_st"].fillna(False).astype(bool)
        frame.loc[is_st, "filter_reason"] = _append_reason(frame.loc[is_st, "filter_reason"], "is_st")

    if "is_suspended" in frame:
        is_suspended = frame["is_suspended"].fillna(False).astype(bool)
        frame.loc[is_suspended, "filter_reason"] = _append_reason(
            frame.loc[is_suspended, "filter_reason"], "is_suspended"
        )

    if "is_tradeable" in frame:
        not_tradeable = ~frame["is_tradeable"].fillna(True).astype(bool)
        frame.loc[not_tradeable, "filter_reason"] = _append_reason(
            frame.loc[not_tradeable, "filter_reason"], "not_tradeable_status"
        )

    low_turnover = pd.Series(False, index=frame.index)
    if "low_turnover_filtered" in frame:
        low_turnover = low_turnover | frame["low_turnover_filtered"].fillna(False).astype(bool)
    if config.min_turnover is not None and "turnover" in frame:
        turnover = pd.to_numeric(frame["turnover"], errors="coerce")
        low_turnover = low_turnover | (turnover.notna() & (turnover < config.min_turnover))
    frame.loc[low_turnover, "filter_reason"] = _append_reason(frame.loc[low_turnover, "filter_reason"], "low_turnover")

    frame["is_tradeable"] = frame["filter_reason"].eq("")
    frame["is_st"] = frame["is_st"].fillna(False).astype(bool) if "is_st" in frame else False
    frame["is_suspended"] = frame["is_suspended"].fillna(False).astype(bool) if "is_suspended" in frame else False
    frame["low_turnover_filtered"] = low_turnover.astype(bool)
    frame["daily_status_available"] = (
        frame["daily_status_available"].fillna(False).astype(bool) if "daily_status_available" in frame else False
    )

    clean = frame[frame["is_tradeable"]].copy()
    clean["rank"] = clean.groupby("signal_date")["raw_score"].rank(method="first", ascending=False)
    clean["score"] = clean["raw_score"]
    clean["neutral_score"] = pd.NA

    audit = (
        frame.assign(filter_reason=frame["filter_reason"].replace("", "kept"))
        .groupby(["signal_date", "filter_reason"], dropna=False)
        .size()
        .reset_index(name="row_count")
    )
    audit["note"] = (
        audit["filter_reason"]
        .map(
            {
                "kept": "",
                "before_list_or_price_start": "按 RQAlpha 覆盖起始日过滤，近似上市前不可交易过滤。",
                "after_price_end": "按 RQAlpha 覆盖结束日过滤，避免目标交易日无法估值或交易。",
                "listed_days_below_min": "按 signal_date 可得上市天数过滤。",
                "missing_daily_status": "缺少 signal_date 对应 daily_status，阻止进入可执行候选。",
                "is_st": "按 signal_date 可得 ST 状态过滤。",
                "is_suspended": "按 signal_date 可得停牌状态过滤。",
                "not_tradeable_status": "按 signal_date 可得不可交易状态过滤。",
                "low_turnover": "按 signal_date 可得低换手状态过滤。",
            }
        )
        .fillna("")
    )
    audit["daily_status_limitation"] = (
        "已接入 daily_status fixture 或输入，ST/停牌/低换手/上市天数按 signal_date 过滤。"
        if daily_status is not None
        else "MVP-1 未传入完整 daily_status，ST/停牌/低换手过滤由 RQAlpha 执行侧和后续任务补强。"
    )
    return clean, audit


def _merge_daily_status(frame: pd.DataFrame, daily_status: pd.DataFrame | None) -> pd.DataFrame:
    if daily_status is None:
        return frame
    status = daily_status.copy()
    if "trade_date" in status and "signal_date" not in status:
        status = status.rename(columns={"trade_date": "signal_date"})
    if "date" in status and "signal_date" not in status:
        status = status.rename(columns={"date": "signal_date"})
    if "instrument_id" in status and "qlib_code" not in status:
        status["qlib_code"] = status["instrument_id"].astype(str).map(_instrument_id_to_qlib_code)
    if "daily_status_available" not in status:
        status["daily_status_available"] = True

    status["signal_date"] = pd.to_datetime(status["signal_date"]).dt.strftime("%Y-%m-%d")
    join_columns = [column for column in ("signal_date", "qlib_code", "rqalpha_code") if column in status.columns]
    if "signal_date" not in join_columns or "qlib_code" not in join_columns:
        raise FrozenTop5BuildError("daily_status_missing_join_columns:signal_date,qlib_code")
    keep_columns = join_columns + [
        column
        for column in (
            "daily_status_available",
            "is_st",
            "is_suspended",
            "is_tradeable",
            "turnover",
            "listed_days",
            "low_turnover_filtered",
        )
        if column in status.columns
    ]
    merged = frame.merge(status[keep_columns], on=join_columns, how="left")
    if "daily_status_available" in merged:
        merged["daily_status_available"] = merged["daily_status_available"].fillna(False)
    return merged


def _instrument_id_to_qlib_code(value: str) -> str:
    token = str(value)
    if token.startswith(("SH", "SZ")):
        return token
    if token.startswith("6"):
        return f"SH{token.zfill(6)}"
    return f"SZ{token.zfill(6)}"


def build_targets_from_clean_scores(
    clean_score: pd.DataFrame,
    gate_state: pd.DataFrame,
    calendar: TradingCalendar,
    config: FrozenTop5Config,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    gate = gate_state.copy()
    gate["signal_date"] = pd.to_datetime(gate["signal_date"]).dt.strftime("%Y-%m-%d")
    gate["trade_date"] = gate["signal_date"].map(lambda value: str(calendar.next_trade_date(value)))

    targets: list[dict[str, object]] = []
    states: list[dict[str, object]] = []
    candidates: list[dict[str, object]] = []
    last_rebalance_index: int | None = None
    had_stock_exposure = False

    for index, row in gate.sort_values("signal_date").reset_index(drop=True).iterrows():
        signal_date = str(row["signal_date"])
        trade_date = str(row["trade_date"])
        gate_value = bool(row["gate_value"])

        if not gate_value:
            states.append(
                _state_row(
                    signal_date,
                    trade_date,
                    config,
                    portfolio_state="cash_only",
                    target_gross_exposure=0.0,
                    expected_cash_exposure=1.0,
                    selected_count=0,
                    executable_count=0,
                    blocked_count=0,
                    state_reason="non_high_vol_signal_date_gate_priority",
                    gate_value=False,
                )
            )
            had_stock_exposure = False
            continue

        should_rebalance = (
            last_rebalance_index is None
            or not had_stock_exposure
            or (index - last_rebalance_index) >= config.holding_period
        )
        day_scores = clean_score[clean_score["signal_date"] == signal_date].sort_values("score", ascending=False)
        if day_scores.empty:
            states.append(
                _state_row(
                    signal_date,
                    trade_date,
                    config,
                    portfolio_state="blocked",
                    target_gross_exposure=0.0,
                    expected_cash_exposure=1.0,
                    selected_count=0,
                    executable_count=0,
                    blocked_count=1,
                    state_reason="no_clean_score_after_filter",
                    gate_value=True,
                )
            )
            continue

        if not should_rebalance:
            states.append(
                _state_row(
                    signal_date,
                    trade_date,
                    config,
                    portfolio_state="no_signal",
                    target_gross_exposure=0.0,
                    expected_cash_exposure=0.0,
                    selected_count=0,
                    executable_count=0,
                    blocked_count=0,
                    state_reason="hold_interval_not_elapsed",
                    gate_value=True,
                )
            )
            continue

        selected = day_scores.head(config.topk).copy()
        selected_count = int(len(selected))
        if selected_count == 0:
            continue
        weight = config.max_gross_exposure / selected_count
        for rank, (_idx, selected_row) in enumerate(selected.iterrows(), start=1):
            target = {
                "signal_date": signal_date,
                "trade_date": trade_date,
                "rqalpha_code": selected_row["rqalpha_code"],
                "target_weight": weight,
                "desired_target_weight": weight,
                "executable_target_weight": weight,
                "score": float(selected_row["score"]),
                "raw_score": float(selected_row["raw_score"]),
                "neutral_score": pd.NA,
                "industry": pd.NA,
                "rank": rank,
                "model_version": selected_row.get("model_version", config.model_version),
                "portfolio_version": config.portfolio_version,
                "rebalance_flag": True,
                "action_type": "rebalance",
                "reason": "topk_selected_high_vol_hold5_rebalance",
                "qlib_code": selected_row["qlib_code"],
                "is_tradeable": True,
                "is_st": False,
                "is_suspended": False,
            }
            targets.append(target)
            candidates.append({**target, "candidate_rank": rank, "selection_stage": "candidate_selection"})

        states.append(
            _state_row(
                signal_date,
                trade_date,
                config,
                portfolio_state="target_ready",
                target_gross_exposure=config.max_gross_exposure,
                expected_cash_exposure=max(0.0, 1.0 - config.max_gross_exposure),
                selected_count=selected_count,
                executable_count=selected_count,
                blocked_count=0,
                state_reason="high_vol_top5_rebalance",
                gate_value=True,
            )
        )
        last_rebalance_index = int(index)
        had_stock_exposure = True

    target_weights = pd.DataFrame(targets)
    portfolio_state = pd.DataFrame(states)
    candidate_selection = pd.DataFrame(candidates)
    return target_weights, portfolio_state, candidate_selection


def _state_row(
    signal_date: str,
    trade_date: str,
    config: FrozenTop5Config,
    *,
    portfolio_state: str,
    target_gross_exposure: float,
    expected_cash_exposure: float,
    selected_count: int,
    executable_count: int,
    blocked_count: int,
    state_reason: str,
    gate_value: bool,
) -> dict[str, object]:
    return {
        "signal_date": signal_date,
        "trade_date": trade_date,
        "portfolio_version": config.portfolio_version,
        "portfolio_state": portfolio_state,
        "target_gross_exposure": target_gross_exposure,
        "expected_cash_exposure": expected_cash_exposure,
        "selected_count": selected_count,
        "executable_count": executable_count,
        "blocked_count": blocked_count,
        "state_reason": state_reason,
        "gate_source": config.gate_source,
        "gate_value": gate_value,
    }


def _append_reason(existing: pd.Series, reason: str) -> pd.Series:
    return existing.map(lambda value: reason if not value else f"{value}|{reason}")


def _read_calendar_dates(calendar_path: str | Path) -> list[str]:
    path = Path(calendar_path).expanduser()
    if path.suffix == ".parquet":
        frame = pd.read_parquet(path)
        if "trade_date" not in frame:
            raise FrozenTop5BuildError(f"calendar_parquet_missing_trade_date:{path}")
        return frame["trade_date"].astype(str).tolist()
    if path.suffix == ".csv":
        frame = pd.read_csv(path)
        if "trade_date" not in frame:
            raise FrozenTop5BuildError(f"calendar_csv_missing_trade_date:{path}")
        return frame["trade_date"].astype(str).tolist()
    if path.suffix == ".npy":
        values = np.load(path, allow_pickle=True).tolist()
        return [_calendar_value_to_iso(value) for value in values]
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _calendar_value_to_iso(value: object) -> str:
    token = str(value)
    if token.isdigit() and len(token) == 8:
        return f"{token[:4]}-{token[4:6]}-{token[6:8]}"
    return pd.to_datetime(value).strftime("%Y-%m-%d")
