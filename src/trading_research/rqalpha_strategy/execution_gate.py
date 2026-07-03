from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


ALLOWED_EXECUTION_LABELS = {
    "t_plus_1_open_auction_verified",
    "minute_next_bar_verified",
    "daily_current_bar_fallback",
}

REQUIRED_EXECUTION_ASSUMPTION_FIELDS = {
    "execution_label",
    "trigger_phase",
    "signal_date_policy",
    "target_trade_date_policy",
    "order_submit_time",
    "fill_price_basis",
    "valuation_price_basis",
    "frequency",
    "matching_type",
    "is_t_plus_1",
    "is_open_execution",
    "is_fallback",
    "evidence_paths",
}


@dataclass(frozen=True)
class GateCheckResult:
    ok: bool
    reason: str
    missing_fields: tuple[str, ...] = ()


def validate_execution_assumption_fields(assumption: Mapping[str, Any]) -> GateCheckResult:
    missing = tuple(sorted(field for field in REQUIRED_EXECUTION_ASSUMPTION_FIELDS if field not in assumption))
    if missing:
        return GateCheckResult(ok=False, reason="execution_assumption_missing_fields", missing_fields=missing)

    execution_label = assumption.get("execution_label")
    if execution_label not in ALLOWED_EXECUTION_LABELS:
        return GateCheckResult(ok=False, reason="execution_label_not_allowed")

    return GateCheckResult(ok=True, reason="execution_assumption_valid")


def validate_main_backtest_gate(execution_spike_passed: bool, execution_assumption_path: str | Path) -> GateCheckResult:
    assumption_path = Path(execution_assumption_path)
    if not execution_spike_passed:
        return GateCheckResult(ok=False, reason="execution_spike_not_passed")
    if not assumption_path.exists():
        return GateCheckResult(ok=False, reason="execution_assumption_missing")
    return GateCheckResult(ok=True, reason="execution_gate_passed")
