from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Iterable

import pandas as pd

from trading_research.data_pipeline.calendar import TradingCalendar
from trading_research.utils.hashing import sha256_file


ALLOWED_ACTION_TYPES = {
    "rebalance",
    "hold",
    "cash_only",
    "forced_liquidation",
    "no_signal",
    "blocked",
}

ALLOWED_PORTFOLIO_STATES = {
    "target_ready",
    "cash_only",
    "forced_liquidation",
    "no_signal",
    "blocked",
    "partial_execution",
}

TARGET_WEIGHT_REQUIRED_COLUMNS = {
    "signal_date",
    "trade_date",
    "rqalpha_code",
    "target_weight",
    "desired_target_weight",
    "executable_target_weight",
    "portfolio_version",
    "action_type",
    "reason",
}

PORTFOLIO_STATE_REQUIRED_COLUMNS = {
    "signal_date",
    "trade_date",
    "portfolio_version",
    "portfolio_state",
    "target_gross_exposure",
    "expected_cash_exposure",
    "selected_count",
    "executable_count",
    "blocked_count",
    "state_reason",
    "gate_source",
    "gate_value",
}


class TargetPortfolioError(ValueError):
    pass


@dataclass(frozen=True)
class TargetPortfolioValidationIssue:
    field: str
    reason: str
    row_index: int | None = None


@dataclass(frozen=True)
class TargetPortfolioWriteResult:
    target_weights_path: str
    portfolio_state_path: str
    metadata_path: str
    target_weights_sha256: str
    portfolio_state_sha256: str


def validate_target_portfolio(
    target_weights: pd.DataFrame,
    portfolio_state: pd.DataFrame,
    calendar: TradingCalendar,
    max_gross_exposure: float = 1.0,
    max_single_weight: float | None = None,
    max_turnover: float | None = None,
) -> list[TargetPortfolioValidationIssue]:
    issues: list[TargetPortfolioValidationIssue] = []
    issues.extend(_missing_columns(target_weights, TARGET_WEIGHT_REQUIRED_COLUMNS, "target_weights"))
    issues.extend(_missing_columns(portfolio_state, PORTFOLIO_STATE_REQUIRED_COLUMNS, "portfolio_state"))
    if issues:
        return issues

    for idx, row in target_weights.iterrows():
        weight = float(row["target_weight"])
        if weight < 0:
            issues.append(TargetPortfolioValidationIssue("target_weight", "negative_weight", int(idx)))
        if max_single_weight is not None and weight > max_single_weight:
            issues.append(TargetPortfolioValidationIssue("target_weight", "single_weight_exceeds_limit", int(idx)))
        if row["action_type"] not in ALLOWED_ACTION_TYPES:
            issues.append(TargetPortfolioValidationIssue("action_type", "unsupported_action_type", int(idx)))
        if bool(row.get("is_tradeable") is False):
            issues.append(TargetPortfolioValidationIssue("is_tradeable", "not_tradeable", int(idx)))
        if bool(row.get("is_st") is True):
            issues.append(TargetPortfolioValidationIssue("is_st", "st_security_not_allowed", int(idx)))
        if bool(row.get("is_suspended") is True):
            issues.append(TargetPortfolioValidationIssue("is_suspended", "suspended_security_not_allowed", int(idx)))

    grouped = target_weights.groupby(["signal_date", "trade_date", "portfolio_version"], dropna=False)
    for (signal_date, trade_date, _portfolio_version), group in grouped:
        try:
            expected_trade_date = calendar.next_trade_date(signal_date)
        except Exception as exc:
            issues.append(TargetPortfolioValidationIssue("signal_date", f"calendar_alignment_failed:{exc}", None))
            continue
        if str(expected_trade_date) != str(pd.to_datetime(trade_date).date()):
            issues.append(TargetPortfolioValidationIssue("trade_date", "trade_date_not_next_trading_date", None))
        if float(group["target_weight"].sum()) > max_gross_exposure + 1e-12:
            issues.append(TargetPortfolioValidationIssue("target_weight", "gross_exposure_exceeds_limit", None))

    for idx, row in portfolio_state.iterrows():
        if row["portfolio_state"] not in ALLOWED_PORTFOLIO_STATES:
            issues.append(TargetPortfolioValidationIssue("portfolio_state", "unsupported_portfolio_state", int(idx)))
        if row["portfolio_state"] == "cash_only" and float(row["target_gross_exposure"]) != 0.0:
            issues.append(TargetPortfolioValidationIssue("target_gross_exposure", "cash_only_requires_zero_exposure", int(idx)))
        if row["portfolio_state"] == "no_signal":
            same_day = target_weights[
                (target_weights["signal_date"] == row["signal_date"])
                & (target_weights["trade_date"] == row["trade_date"])
                & (target_weights["portfolio_version"] == row["portfolio_version"])
            ]
            if not same_day.empty:
                issues.append(TargetPortfolioValidationIssue("portfolio_state", "no_signal_must_not_have_rows", int(idx)))
        if max_turnover is not None and "turnover" in row and pd.notna(row["turnover"]) and float(row["turnover"]) > max_turnover:
            issues.append(TargetPortfolioValidationIssue("turnover", "turnover_exceeds_limit", int(idx)))

    return issues


def write_target_portfolio_outputs(
    target_weights: pd.DataFrame,
    portfolio_state: pd.DataFrame,
    output_dir: str | Path,
    portfolio_version: str,
    metadata: dict[str, object] | None = None,
) -> TargetPortfolioWriteResult:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    target_path = output / "target_weights.parquet"
    state_path = output / "portfolio_state.parquet"
    metadata_path = output / "target_portfolio_metadata.json"

    target_weights.to_parquet(target_path, index=False)
    portfolio_state.to_parquet(state_path, index=False)
    payload = {
        "portfolio_version": portfolio_version,
        "target_weights_path": str(target_path),
        "portfolio_state_path": str(state_path),
        "target_weights_row_count": int(len(target_weights)),
        "portfolio_state_row_count": int(len(portfolio_state)),
        "target_weights_sha256": sha256_file(target_path),
        "portfolio_state_sha256": sha256_file(state_path),
        "information_boundaries": {
            "desired_target_weight": "signal_time_available",
            "executable_target_weight": "pre_trade_available",
            "performance_analysis": "post_trade_realized",
        },
        "metadata": metadata or {},
    }
    metadata_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return TargetPortfolioWriteResult(
        target_weights_path=str(target_path),
        portfolio_state_path=str(state_path),
        metadata_path=str(metadata_path),
        target_weights_sha256=payload["target_weights_sha256"],
        portfolio_state_sha256=payload["portfolio_state_sha256"],
    )


def raise_if_invalid(issues: Iterable[TargetPortfolioValidationIssue]) -> None:
    issue_list = list(issues)
    if issue_list:
        summary = ";".join(f"{issue.field}:{issue.reason}" for issue in issue_list[:10])
        raise TargetPortfolioError(f"target_portfolio_invalid:{summary}")


def _missing_columns(
    frame: pd.DataFrame,
    required: set[str],
    frame_name: str,
) -> list[TargetPortfolioValidationIssue]:
    return [
        TargetPortfolioValidationIssue(field=frame_name, reason=f"missing_column:{column}")
        for column in sorted(required - set(frame.columns))
    ]
