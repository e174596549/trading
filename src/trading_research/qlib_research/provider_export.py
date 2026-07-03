from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import pandas as pd


DEFAULT_QLIB_EXPORT_FIELDS = ("open", "high", "low", "close", "volume", "money", "factor", "vwap")


class WarehouseQlibExportError(ValueError):
    pass


@dataclass(frozen=True)
class WarehouseQlibExportMetadata:
    ok: bool
    reason: str
    warehouse_dir: str
    provider_dir: str
    required_fields: tuple[str, ...]
    missing_fields: tuple[str, ...]
    date_start: str | None
    date_end: str | None
    calendar_count: int
    instrument_count: int
    daily_bar_rows: int
    rqalpha_bundle_manifest_sha256: str | None
    warehouse_snapshot_id: str | None
    field_mapping_version: str | None
    adjustment_policy: str | None
    status_policy: str | None
    known_gaps: tuple[str, ...]
    generated_at_utc: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["required_fields"] = list(self.required_fields)
        data["missing_fields"] = list(self.missing_fields)
        data["known_gaps"] = list(self.known_gaps)
        return data

    def write_json(self, path: str | Path) -> None:
        output = Path(path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def collect_warehouse_to_qlib_export_metadata(
    warehouse_dir: str | Path,
    provider_dir: str | Path,
    required_fields: tuple[str, ...] = DEFAULT_QLIB_EXPORT_FIELDS,
    generated_at_utc: str | None = None,
) -> WarehouseQlibExportMetadata:
    warehouse = Path(warehouse_dir)
    metadata = _load_warehouse_metadata(warehouse)
    daily_bar = _read_table(warehouse, "daily_bar")
    dim_instrument = _read_table(warehouse, "dim_instrument")
    trading_calendar = _read_table(warehouse, "trading_calendar")

    missing_fields = tuple(field for field in required_fields if field not in daily_bar.columns)
    if "trade_date" in daily_bar and not daily_bar.empty:
        dates = pd.to_datetime(daily_bar["trade_date"]).dt.strftime("%Y-%m-%d")
        date_start = str(dates.min())
        date_end = str(dates.max())
    else:
        date_start = None
        date_end = None

    if "qlib_code" in dim_instrument:
        instrument_count = int(dim_instrument["qlib_code"].nunique())
    elif "instrument_id" in dim_instrument:
        instrument_count = int(dim_instrument["instrument_id"].nunique())
    else:
        instrument_count = 0

    reason = "warehouse_to_qlib_export_ready" if not missing_fields else "qlib_export_missing_required_fields"
    return WarehouseQlibExportMetadata(
        ok=not missing_fields,
        reason=reason,
        warehouse_dir=str(warehouse),
        provider_dir=str(Path(provider_dir)),
        required_fields=tuple(required_fields),
        missing_fields=missing_fields,
        date_start=date_start,
        date_end=date_end,
        calendar_count=int(len(trading_calendar)),
        instrument_count=instrument_count,
        daily_bar_rows=int(len(daily_bar)),
        rqalpha_bundle_manifest_sha256=metadata.get("rqalpha_bundle_manifest_sha256"),
        warehouse_snapshot_id=metadata.get("warehouse_snapshot_id"),
        field_mapping_version=metadata.get("field_mapping_version"),
        adjustment_policy=metadata.get("adjustment_policy"),
        status_policy=metadata.get("status_policy"),
        known_gaps=tuple(str(item) for item in metadata.get("known_gaps", [])),
        generated_at_utc=generated_at_utc or datetime.now(timezone.utc).isoformat(),
    )


def raise_if_export_not_ready(metadata: WarehouseQlibExportMetadata) -> None:
    if metadata.ok:
        return
    raise WarehouseQlibExportError(
        "warehouse_to_qlib_export_not_ready:"
        + ",".join(metadata.missing_fields)
        + f":warehouse={metadata.warehouse_dir}"
    )


def _load_warehouse_metadata(warehouse: Path) -> dict[str, Any]:
    path = warehouse / "warehouse_snapshot_metadata.json"
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise WarehouseQlibExportError("warehouse_snapshot_metadata_must_be_mapping")
    return payload


def _read_table(warehouse: Path, table: str) -> pd.DataFrame:
    parquet_path = warehouse / f"{table}.parquet"
    csv_path = warehouse / f"{table}.csv"
    if parquet_path.exists():
        return pd.read_parquet(parquet_path)
    if csv_path.exists():
        return pd.read_csv(csv_path)
    return pd.DataFrame()
