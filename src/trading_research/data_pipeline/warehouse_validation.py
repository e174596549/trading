from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Mapping

import pandas as pd


class WarehouseValidationMode(str, Enum):
    MVP_FROZEN_SIGNAL = "mvp_frozen_signal"
    FULL_RESEARCH = "full_research"


MVP_BLOCKING_INPUTS = frozenset(
    {
        "dim_instrument",
        "trading_calendar",
        "daily_status",
        "frozen_score",
        "high_vol_gate",
        "rqalpha_data_coverage",
    }
)

FULL_RESEARCH_BLOCKING_INPUTS = MVP_BLOCKING_INPUTS | frozenset(
    {
        "daily_bar",
        "industry",
        "index_member",
        "fundamentals_pit",
        "corporate_action",
    }
)

FULL_RESEARCH_ONLY_INPUTS = FULL_RESEARCH_BLOCKING_INPUTS - MVP_BLOCKING_INPUTS


WAREHOUSE_TABLE_SCHEMAS: dict[str, frozenset[str]] = {
    "dim_instrument": frozenset(
        {
            "instrument_id",
            "qlib_code",
            "rqalpha_code",
            "exchange",
            "list_date",
            "is_active",
        }
    ),
    "trading_calendar": frozenset({"trade_date"}),
    "daily_bar": frozenset(
        {
            "trade_date",
            "instrument_id",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "money",
            "factor",
            "vwap",
        }
    ),
    "daily_status": frozenset(
        {
            "trade_date",
            "instrument_id",
            "is_suspended",
            "is_st",
            "is_limit_up",
            "is_limit_down",
            "is_tradeable",
            "turnover",
            "listed_days",
        }
    ),
    "industry": frozenset({"trade_date", "instrument_id", "industry_code", "industry_name"}),
    "index_member": frozenset({"trade_date", "index_code", "instrument_id", "member_weight"}),
    "fundamentals_pit": frozenset({"instrument_id", "announce_date", "report_period"}),
    "corporate_action": frozenset({"trade_date", "instrument_id", "action_type"}),
}


@dataclass(frozen=True)
class WarehouseValidationResult:
    mode: WarehouseValidationMode
    ok: bool
    blocking_missing: tuple[str, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class WarehouseTableValidationIssue:
    table: str
    reason: str
    field: str | None = None


@dataclass(frozen=True)
class WarehouseTableValidationResult:
    mode: WarehouseValidationMode
    ok: bool
    issues: tuple[WarehouseTableValidationIssue, ...]


def normalize_validation_mode(mode: str | WarehouseValidationMode) -> WarehouseValidationMode:
    if isinstance(mode, WarehouseValidationMode):
        return mode
    try:
        return WarehouseValidationMode(str(mode))
    except ValueError as exc:
        raise ValueError(f"unsupported_warehouse_validation_mode:{mode}") from exc


def required_inputs_for_mode(mode: str | WarehouseValidationMode) -> frozenset[str]:
    normalized = normalize_validation_mode(mode)
    if normalized == WarehouseValidationMode.MVP_FROZEN_SIGNAL:
        return MVP_BLOCKING_INPUTS
    return FULL_RESEARCH_BLOCKING_INPUTS


def validate_warehouse_inputs(
    mode: str | WarehouseValidationMode,
    available_inputs: Mapping[str, bool | str | Path | None],
) -> WarehouseValidationResult:
    normalized = normalize_validation_mode(mode)
    required = required_inputs_for_mode(normalized)
    available_names = {name for name, value in available_inputs.items() if is_input_available(value)}

    blocking_missing = tuple(sorted(required - available_names))
    warnings: list[str] = []

    if normalized == WarehouseValidationMode.MVP_FROZEN_SIGNAL:
        for name in sorted(FULL_RESEARCH_ONLY_INPUTS - available_names):
            warnings.append(f"full_research_input_missing:{name}")

    return WarehouseValidationResult(
        mode=normalized,
        ok=not blocking_missing,
        blocking_missing=blocking_missing,
        warnings=tuple(warnings),
    )


def is_input_available(value: bool | str | Path | None) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    path = Path(value)
    return path.exists()


def validate_warehouse_tables(
    warehouse_root: str | Path,
    mode: str | WarehouseValidationMode,
) -> WarehouseTableValidationResult:
    normalized = normalize_validation_mode(mode)
    required_tables = required_inputs_for_mode(normalized)
    root = Path(warehouse_root)
    issues: list[WarehouseTableValidationIssue] = []

    for table in sorted(required_tables & set(WAREHOUSE_TABLE_SCHEMAS)):
        path = _resolve_table_path(root, table)
        if path is None:
            severity = "missing_blocking_table"
            issues.append(WarehouseTableValidationIssue(table=table, reason=severity))
            continue
        frame = _read_table_head(path)
        missing_columns = sorted(WAREHOUSE_TABLE_SCHEMAS[table] - set(frame.columns))
        for column in missing_columns:
            issues.append(WarehouseTableValidationIssue(table=table, reason="missing_required_column", field=column))
        issues.extend(_table_semantic_issues(table, frame))

    if normalized == WarehouseValidationMode.MVP_FROZEN_SIGNAL:
        for table in sorted(FULL_RESEARCH_ONLY_INPUTS & set(WAREHOUSE_TABLE_SCHEMAS)):
            if _resolve_table_path(root, table) is None:
                issues.append(WarehouseTableValidationIssue(table=table, reason="missing_full_research_warning"))

    blocking = [issue for issue in issues if not issue.reason.endswith("_warning")]
    return WarehouseTableValidationResult(mode=normalized, ok=not blocking, issues=tuple(issues))


def _resolve_table_path(root: Path, table: str) -> Path | None:
    for suffix in (".parquet", ".csv"):
        path = root / f"{table}{suffix}"
        if path.exists():
            return path
    return None


def _read_table_head(path: Path) -> pd.DataFrame:
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    return pd.read_csv(path)


def _table_semantic_issues(table: str, frame: pd.DataFrame) -> list[WarehouseTableValidationIssue]:
    issues: list[WarehouseTableValidationIssue] = []
    if table == "dim_instrument" and not frame.empty:
        active = frame[frame["is_active"].astype(bool)] if "is_active" in frame else frame
        for column in ("instrument_id", "qlib_code", "rqalpha_code"):
            if column in active and active[column].duplicated().any():
                issues.append(WarehouseTableValidationIssue(table=table, reason="duplicate_active_value", field=column))
    if table == "trading_calendar" and "trade_date" in frame and frame["trade_date"].duplicated().any():
        issues.append(WarehouseTableValidationIssue(table=table, reason="duplicate_trade_date", field="trade_date"))
    if table in {"daily_bar", "daily_status"} and {"trade_date", "instrument_id"}.issubset(frame.columns):
        if frame.duplicated(["trade_date", "instrument_id"]).any():
            issues.append(WarehouseTableValidationIssue(table=table, reason="duplicate_date_instrument"))
    if table == "index_member" and {"trade_date", "index_code", "instrument_id"}.issubset(frame.columns):
        if frame.duplicated(["trade_date", "index_code", "instrument_id"]).any():
            issues.append(WarehouseTableValidationIssue(table=table, reason="duplicate_index_member"))
    return issues
