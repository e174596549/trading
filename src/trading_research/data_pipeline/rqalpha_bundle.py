from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import pickle
from typing import Any

import numpy as np
import pandas as pd
import yaml

from trading_research.utils.hashing import sha256_bytes, sha256_file


REQUIRED_BUNDLE_FILES = (
    "stocks.h5",
    "indexes.h5",
    "funds.h5",
    "futures.h5",
    "trading_dates.npy",
    "instruments.pk",
    "suspended_days.h5",
    "st_stock_days.h5",
    "dividends.h5",
    "split_factor.h5",
    "ex_cum_factor.h5",
)

HDF5_BUNDLE_FILES = {
    "stocks.h5",
    "indexes.h5",
    "funds.h5",
    "futures.h5",
    "suspended_days.h5",
    "st_stock_days.h5",
    "dividends.h5",
    "split_factor.h5",
    "ex_cum_factor.h5",
}


class RQAlphaBundleError(ValueError):
    pass


@dataclass(frozen=True)
class RQAlphaWarehouseBuildResult:
    warehouse_dir: str
    warehouse_snapshot_id: str
    rqalpha_bundle_manifest_sha256: str
    field_mapping_version: str | None
    dim_instrument_path: str
    trading_calendar_path: str
    daily_bar_path: str
    daily_status_path: str
    corporate_action_path: str
    metadata_path: str
    instrument_count: int
    trading_date_count: int
    daily_bar_rows: int
    daily_status_rows: int
    corporate_action_rows: int

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass(frozen=True)
class RQAlphaQlibProviderExportResult:
    provider_dir: str
    qlib_provider_export_id: str
    rqalpha_bundle_manifest_sha256: str
    warehouse_snapshot_id: str
    field_mapping_version: str | None
    adjustment_policy: str
    status_policy: str
    calendar_path: str
    instrument_path: str
    metadata_path: str
    feature_field_count: int
    instrument_count: int

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass(frozen=True)
class QlibProviderSmokeResult:
    ok: bool
    reason: str
    provider_dir: str
    calendar_count: int
    instrument_count: int
    required_fields: tuple[str, ...]
    missing_fields: tuple[str, ...]
    sample_feature_values: dict[str, list[float]]

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def build_rqalpha_bundle_manifest(
    bundle_dir: str | Path,
    benchmark: str = "000300.XSHG",
    generated_at_utc: str | None = None,
    hdf5_sample_limit: int = 5,
) -> dict[str, Any]:
    bundle = Path(bundle_dir)
    if not bundle.exists():
        raise RQAlphaBundleError(f"rqalpha_bundle_not_found:{bundle}")

    files = {name: _bundle_file_record(bundle / name, name, hdf5_sample_limit) for name in REQUIRED_BUNDLE_FILES}
    trading_calendar = _inspect_trading_dates(bundle / "trading_dates.npy")
    instruments = _inspect_instruments(bundle / "instruments.pk", benchmark)

    payload: dict[str, Any] = {
        "bundle_path": str(bundle),
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc).isoformat(),
        "required_files": files,
        "required_file_presence_ok": all(record["exists"] for record in files.values()),
        "trading_calendar": trading_calendar,
        "instruments": instruments,
        "benchmark": {"rqalpha_code": benchmark, "available": instruments["benchmark_available"]},
    }
    fingerprint_payload = {key: value for key, value in payload.items() if key != "generated_at_utc"}
    payload["rqalpha_bundle_manifest_sha256"] = sha256_bytes(
        json.dumps(fingerprint_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )
    return payload


def write_json(payload: dict[str, Any], path: str | Path) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def write_markdown_report(title: str, body: str, path: str | Path) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(f"# {title}\n\n{body.rstrip()}\n", encoding="utf-8")


def load_field_mapping(path: str | Path) -> dict[str, Any]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def build_rqalpha_warehouse_snapshot(
    bundle_dir: str | Path,
    output_dir: str | Path,
    field_mapping_path: str | Path,
    manifest: dict[str, Any] | None = None,
    generated_at_utc: str | None = None,
    instrument_types: tuple[str, ...] = ("CS", "INDX", "ETF", "LOF", "Fund", "Future"),
    max_instruments: int | None = None,
) -> RQAlphaWarehouseBuildResult:
    bundle = Path(bundle_dir)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)

    manifest_payload = manifest or build_rqalpha_bundle_manifest(bundle)
    mapping = load_field_mapping(field_mapping_path)
    calendar = _read_rqalpha_calendar_dates(bundle / "trading_dates.npy")
    instrument_records = _select_instruments(
        _load_instruments(bundle / "instruments.pk"),
        instrument_types=instrument_types,
        max_instruments=max_instruments,
    )
    dim_instrument = pd.DataFrame([_instrument_row(record) for record in instrument_records])
    trading_calendar = pd.DataFrame({"trade_date": calendar})
    daily_bar = _read_daily_bar(bundle, instrument_records)
    daily_status = _build_daily_status(bundle, daily_bar)
    corporate_action = _read_corporate_actions(bundle, instrument_records)

    dim_instrument_path = output / "dim_instrument.parquet"
    trading_calendar_path = output / "trading_calendar.parquet"
    daily_bar_path = output / "daily_bar.parquet"
    daily_status_path = output / "daily_status.parquet"
    corporate_action_path = output / "corporate_action.parquet"
    dim_instrument.to_parquet(dim_instrument_path, index=False)
    trading_calendar.to_parquet(trading_calendar_path, index=False)
    daily_bar.to_parquet(daily_bar_path, index=False)
    daily_status.to_parquet(daily_status_path, index=False)
    corporate_action.to_parquet(corporate_action_path, index=False)

    metadata = {
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc).isoformat(),
        "rqalpha_bundle_path": str(bundle),
        "rqalpha_bundle_manifest_sha256": manifest_payload["rqalpha_bundle_manifest_sha256"],
        "field_mapping_path": str(field_mapping_path),
        "field_mapping_version": mapping.get("mapping_version"),
        "adjustment_policy": mapping.get("default_adjustment_policy"),
        "status_policy": mapping.get("default_status_policy"),
        "known_gaps": mapping.get("known_gaps", []),
        "tables": {
            "dim_instrument": {"path": str(dim_instrument_path), "rows": int(len(dim_instrument))},
            "trading_calendar": {"path": str(trading_calendar_path), "rows": int(len(trading_calendar))},
            "daily_bar": {"path": str(daily_bar_path), "rows": int(len(daily_bar))},
            "daily_status": {"path": str(daily_status_path), "rows": int(len(daily_status))},
            "corporate_action": {"path": str(corporate_action_path), "rows": int(len(corporate_action))},
        },
    }
    metadata["warehouse_snapshot_id"] = sha256_bytes(
        json.dumps(metadata, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )
    metadata_path = output / "warehouse_snapshot_metadata.json"
    write_json(metadata, metadata_path)

    write_json(manifest_payload, output / "rqalpha_source_manifest.json")
    return RQAlphaWarehouseBuildResult(
        warehouse_dir=str(output),
        warehouse_snapshot_id=metadata["warehouse_snapshot_id"],
        rqalpha_bundle_manifest_sha256=manifest_payload["rqalpha_bundle_manifest_sha256"],
        field_mapping_version=mapping.get("mapping_version"),
        dim_instrument_path=str(dim_instrument_path),
        trading_calendar_path=str(trading_calendar_path),
        daily_bar_path=str(daily_bar_path),
        daily_status_path=str(daily_status_path),
        corporate_action_path=str(corporate_action_path),
        metadata_path=str(metadata_path),
        instrument_count=int(len(dim_instrument)),
        trading_date_count=int(len(trading_calendar)),
        daily_bar_rows=int(len(daily_bar)),
        daily_status_rows=int(len(daily_status)),
        corporate_action_rows=int(len(corporate_action)),
    )


def export_warehouse_to_qlib_provider(
    warehouse_dir: str | Path,
    provider_dir: str | Path,
    required_fields: tuple[str, ...] = ("open", "high", "low", "close", "volume", "money", "factor", "vwap"),
) -> RQAlphaQlibProviderExportResult:
    warehouse = Path(warehouse_dir)
    provider = Path(provider_dir)
    provider.mkdir(parents=True, exist_ok=True)
    metadata = json.loads((warehouse / "warehouse_snapshot_metadata.json").read_text(encoding="utf-8"))
    dim_instrument = pd.read_parquet(warehouse / "dim_instrument.parquet")
    trading_calendar = pd.read_parquet(warehouse / "trading_calendar.parquet")
    daily_bar = pd.read_parquet(warehouse / "daily_bar.parquet")

    missing = [field for field in required_fields if field not in daily_bar.columns]
    if missing:
        raise RQAlphaBundleError(f"qlib_export_missing_required_fields:{','.join(missing)}")

    calendar = trading_calendar["trade_date"].astype(str).tolist()
    calendar_index = {date: index for index, date in enumerate(calendar)}
    calendars_dir = provider / "calendars"
    instruments_dir = provider / "instruments"
    features_dir = provider / "features"
    calendars_dir.mkdir(parents=True, exist_ok=True)
    instruments_dir.mkdir(parents=True, exist_ok=True)
    features_dir.mkdir(parents=True, exist_ok=True)
    (calendars_dir / "day.txt").write_text("\n".join(calendar) + "\n", encoding="utf-8")

    stock_dim = dim_instrument[dim_instrument["instrument_type"].eq("CS")].copy()
    bar_stock_codes = set(daily_bar.loc[daily_bar["instrument_type"].eq("CS"), "qlib_code"].astype(str))
    stock_dim = stock_dim[stock_dim["qlib_code"].isin(bar_stock_codes)].sort_values("qlib_code")
    instrument_lines: list[str] = []
    field_write_count = 0
    for _, instrument in stock_dim.iterrows():
        qlib_code = str(instrument["qlib_code"]).upper()
        rows = daily_bar[daily_bar["qlib_code"].eq(qlib_code)].copy().sort_values("trade_date")
        if rows.empty:
            continue
        start_date = str(rows["trade_date"].iloc[0])
        end_date = str(rows["trade_date"].iloc[-1])
        instrument_lines.append(f"{qlib_code}\t{start_date}\t{end_date}")
        feature_output_dir = features_dir / qlib_code.lower()
        feature_output_dir.mkdir(parents=True, exist_ok=True)
        for field in required_fields:
            _write_qlib_feature_bin(
                rows=rows[["trade_date", field]],
                calendar_index=calendar_index,
                field=field,
                output_path=feature_output_dir / f"{field}.day.bin",
            )
            field_write_count += 1
    (instruments_dir / "all.txt").write_text("\n".join(instrument_lines) + ("\n" if instrument_lines else ""), encoding="utf-8")

    export_metadata = {
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "provider_dir": str(provider),
        "warehouse_dir": str(warehouse),
        "rqalpha_bundle_manifest_sha256": metadata["rqalpha_bundle_manifest_sha256"],
        "warehouse_snapshot_id": metadata["warehouse_snapshot_id"],
        "field_mapping_version": metadata.get("field_mapping_version"),
        "adjustment_policy": metadata.get("adjustment_policy"),
        "status_policy": metadata.get("status_policy"),
        "known_gaps": metadata.get("known_gaps", []),
        "required_fields": list(required_fields),
        "calendar_count": len(calendar),
        "instrument_count": len(instrument_lines),
        "feature_field_count": field_write_count,
    }
    export_metadata["qlib_provider_export_id"] = sha256_bytes(
        json.dumps(export_metadata, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )
    metadata_path = provider / "rqalpha_derived_provider_metadata.json"
    write_json(export_metadata, metadata_path)
    return RQAlphaQlibProviderExportResult(
        provider_dir=str(provider),
        qlib_provider_export_id=export_metadata["qlib_provider_export_id"],
        rqalpha_bundle_manifest_sha256=metadata["rqalpha_bundle_manifest_sha256"],
        warehouse_snapshot_id=metadata["warehouse_snapshot_id"],
        field_mapping_version=metadata.get("field_mapping_version"),
        adjustment_policy=str(metadata.get("adjustment_policy") or ""),
        status_policy=str(metadata.get("status_policy") or ""),
        calendar_path=str(calendars_dir / "day.txt"),
        instrument_path=str(instruments_dir / "all.txt"),
        metadata_path=str(metadata_path),
        feature_field_count=field_write_count,
        instrument_count=len(instrument_lines),
    )


def validate_rqalpha_derived_qlib_provider(
    provider_dir: str | Path,
    required_fields: tuple[str, ...] = ("open", "high", "low", "close", "volume", "money", "factor", "vwap"),
) -> QlibProviderSmokeResult:
    provider = Path(provider_dir)
    calendar_path = provider / "calendars" / "day.txt"
    instrument_path = provider / "instruments" / "all.txt"
    if not calendar_path.exists():
        return QlibProviderSmokeResult(False, "missing_calendar", str(provider), 0, 0, required_fields, (), {})
    if not instrument_path.exists():
        return QlibProviderSmokeResult(False, "missing_instruments", str(provider), 0, 0, required_fields, (), {})

    calendar = [line.strip() for line in calendar_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    instruments = [line.split()[0] for line in instrument_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    missing_fields: set[str] = set()
    sample_feature_values: dict[str, list[float]] = {}
    if not instruments:
        return QlibProviderSmokeResult(False, "empty_instruments", str(provider), len(calendar), 0, required_fields, (), {})
    sample_code = instruments[0].lower()
    for field in required_fields:
        path = provider / "features" / sample_code / f"{field}.day.bin"
        if not path.exists():
            missing_fields.add(field)
            continue
        values = np.fromfile(path, dtype="<f4")
        sample_feature_values[field] = [float(value) for value in values[:5]]
    if missing_fields:
        return QlibProviderSmokeResult(
            False,
            "missing_feature_fields",
            str(provider),
            len(calendar),
            len(instruments),
            required_fields,
            tuple(sorted(missing_fields)),
            sample_feature_values,
        )
    return QlibProviderSmokeResult(
        True,
        "rqalpha_derived_qlib_provider_readable",
        str(provider),
        len(calendar),
        len(instruments),
        required_fields,
        (),
        sample_feature_values,
    )


def build_source_switch_acceptance_report(
    manifest: dict[str, Any],
    warehouse_result: RQAlphaWarehouseBuildResult,
    export_result: RQAlphaQlibProviderExportResult,
    smoke_result: QlibProviderSmokeResult,
    legacy_reference_scan: dict[str, Any],
) -> dict[str, Any]:
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "passed" if smoke_result.ok and legacy_reference_scan.get("ok") else "failed",
        "rqalpha_bundle_manifest_sha256": manifest["rqalpha_bundle_manifest_sha256"],
        "rqalpha_bundle_path": manifest["bundle_path"],
        "warehouse_snapshot_id": warehouse_result.warehouse_snapshot_id,
        "qlib_provider_export_id": export_result.qlib_provider_export_id,
        "field_mapping_version": export_result.field_mapping_version,
        "adjustment_policy": export_result.adjustment_policy,
        "status_policy": export_result.status_policy,
        "warehouse": warehouse_result.to_dict(),
        "qlib_provider": export_result.to_dict(),
        "provider_smoke": smoke_result.to_dict(),
        "legacy_provider_cleanup": legacy_reference_scan,
        "training_gate": {
            "required_provider_kind": "rqalpha_derived_qlib_provider",
            "required_same_manifest": True,
            "old_provider_allowed": False,
        },
    }


def _bundle_file_record(path: Path, file_name: str, hdf5_sample_limit: int) -> dict[str, Any]:
    record: dict[str, Any] = {
        "file_name": file_name,
        "path": str(path),
        "exists": path.exists(),
        "size_bytes": path.stat().st_size if path.exists() else None,
        "sha256": sha256_file(path) if path.exists() else None,
    }
    if path.exists() and file_name in HDF5_BUNDLE_FILES:
        record["hdf5"] = _inspect_hdf5(path, sample_limit=hdf5_sample_limit)
    return record


def _inspect_hdf5(path: Path, sample_limit: int) -> dict[str, Any]:
    try:
        import h5py
    except ImportError as exc:
        return {"available": False, "error": f"h5py_unavailable:{exc}"}

    samples: list[dict[str, Any]] = []
    dataset_count = 0
    with h5py.File(path, "r") as h5_file:
        def visit(name: str, obj: Any) -> None:
            nonlocal dataset_count
            if not hasattr(obj, "shape"):
                return
            dataset_count += 1
            if len(samples) < sample_limit:
                dtype = getattr(obj, "dtype", None)
                samples.append(
                    {
                        "name": name,
                        "shape": list(obj.shape),
                        "dtype": str(dtype),
                        "fields": list(dtype.names or []) if dtype is not None and dtype.names else [],
                    }
                )

        h5_file.visititems(visit)
    return {"available": True, "dataset_count": dataset_count, "sample_datasets": samples}


def _inspect_trading_dates(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"available": False, "date_count": 0, "start_date": None, "end_date": None}
    dates = _read_rqalpha_calendar_dates(path)
    return {
        "available": True,
        "date_count": len(dates),
        "start_date": dates[0] if dates else None,
        "end_date": dates[-1] if dates else None,
        "sha256": sha256_file(path),
    }


def _inspect_instruments(path: Path, benchmark: str) -> dict[str, Any]:
    if not path.exists():
        return {"available": False, "total_count": 0, "type_counts": {}, "benchmark_available": False}
    records = _load_instruments(path)
    type_counts: dict[str, int] = {}
    status_counts: dict[str, int] = {}
    stock_count = 0
    benchmark_available = False
    samples: list[dict[str, Any]] = []
    for record in records:
        instrument_type = str(record.get("type", "UNKNOWN"))
        status = str(record.get("status", "UNKNOWN"))
        order_book_id = str(record.get("order_book_id", ""))
        type_counts[instrument_type] = type_counts.get(instrument_type, 0) + 1
        status_counts[status] = status_counts.get(status, 0) + 1
        if instrument_type == "CS":
            stock_count += 1
        if order_book_id == benchmark:
            benchmark_available = True
        if len(samples) < 5:
            samples.append(
                {
                    "order_book_id": order_book_id,
                    "type": instrument_type,
                    "status": status,
                    "listed_date": record.get("listed_date"),
                    "de_listed_date": record.get("de_listed_date"),
                }
            )
    return {
        "available": True,
        "total_count": len(records),
        "stock_count": stock_count,
        "type_counts": dict(sorted(type_counts.items())),
        "status_counts": dict(sorted(status_counts.items())),
        "benchmark_available": benchmark_available,
        "sample": samples,
        "sha256": sha256_file(path),
    }


def _load_instruments(path: Path) -> list[dict[str, Any]]:
    with path.open("rb") as stream:
        payload = pickle.load(stream)
    if isinstance(payload, dict):
        values = payload.values()
    elif isinstance(payload, (list, tuple)):
        values = payload
    else:
        raise RQAlphaBundleError(f"unsupported_instruments_payload:{type(payload).__name__}")

    records = []
    for item in values:
        if isinstance(item, dict):
            records.append(item)
        elif hasattr(item, "__dict__"):
            records.append(dict(item.__dict__))
    return records


def _read_rqalpha_calendar_dates(path: Path) -> list[str]:
    if not path.exists():
        return []
    raw_dates = np.load(path, allow_pickle=True)
    return [_date_token_to_iso(value) for value in raw_dates.tolist()]


def _select_instruments(
    records: list[dict[str, Any]],
    instrument_types: tuple[str, ...],
    max_instruments: int | None,
) -> list[dict[str, Any]]:
    normalized_types = set(instrument_types)
    selected = [
        record
        for record in records
        if record.get("order_book_id") and (not normalized_types or str(record.get("type")) in normalized_types)
    ]
    return selected[:max_instruments] if max_instruments else selected


def _instrument_row(record: dict[str, Any]) -> dict[str, Any]:
    order_book_id = str(record["order_book_id"])
    listed_date = _clean_date(record.get("listed_date"))
    delist_date = _clean_date(record.get("de_listed_date"))
    return {
        "instrument_id": order_book_id,
        "rqalpha_code": order_book_id,
        "qlib_code": _rqalpha_to_qlib_code(order_book_id),
        "exchange": record.get("exchange"),
        "list_date": listed_date,
        "delist_date": delist_date,
        "instrument_type": record.get("type"),
        "symbol": record.get("symbol"),
        "industry_code": record.get("industry_code"),
        "industry_name": record.get("industry_name"),
        "status": record.get("status"),
        "is_active": record.get("status") == "Active",
    }


def _read_daily_bar(bundle: Path, instrument_records: list[dict[str, Any]]) -> pd.DataFrame:
    rows: list[pd.DataFrame] = []
    import h5py

    h5_paths = [bundle / name for name in ("stocks.h5", "indexes.h5", "funds.h5", "futures.h5")]
    handles = [h5py.File(path, "r") for path in h5_paths if path.exists()]
    try:
        for record in instrument_records:
            order_book_id = str(record["order_book_id"])
            dataset = None
            for handle in handles:
                if order_book_id in handle:
                    dataset = handle[order_book_id]
                    break
            if dataset is None:
                continue
            frame = pd.DataFrame(dataset[:])
            if frame.empty:
                continue
            frame["trade_date"] = frame["datetime"].map(_date_token_to_iso)
            frame["instrument_id"] = order_book_id
            frame["rqalpha_code"] = order_book_id
            frame["qlib_code"] = _rqalpha_to_qlib_code(order_book_id)
            frame["instrument_type"] = record.get("type")
            frame["money"] = frame["total_turnover"] if "total_turnover" in frame else np.nan
            volume = pd.to_numeric(frame.get("volume"), errors="coerce")
            money = pd.to_numeric(frame["money"], errors="coerce")
            frame["vwap"] = np.where(volume > 0, money / volume, np.nan)
            frame["factor"] = _factor_values_for_dates(bundle / "ex_cum_factor.h5", order_book_id, frame["trade_date"].tolist())
            wanted = [
                "trade_date",
                "instrument_id",
                "rqalpha_code",
                "qlib_code",
                "instrument_type",
                "open",
                "high",
                "low",
                "close",
                "prev_close",
                "volume",
                "money",
                "vwap",
                "factor",
                "limit_up",
                "limit_down",
                "settlement",
                "prev_settlement",
                "open_interest",
            ]
            for column in wanted:
                if column not in frame:
                    frame[column] = np.nan
            rows.append(frame[wanted])
    finally:
        for handle in handles:
            handle.close()
    if not rows:
        return pd.DataFrame(
            columns=[
                "trade_date",
                "instrument_id",
                "rqalpha_code",
                "qlib_code",
                "instrument_type",
                "open",
                "high",
                "low",
                "close",
                "prev_close",
                "volume",
                "money",
                "vwap",
                "factor",
                "limit_up",
                "limit_down",
                "settlement",
                "prev_settlement",
                "open_interest",
            ]
        )
    return pd.concat(rows, ignore_index=True)


def _build_daily_status(bundle: Path, daily_bar: pd.DataFrame) -> pd.DataFrame:
    if daily_bar.empty:
        return pd.DataFrame(columns=["trade_date", "instrument_id", "is_suspended", "is_st", "is_limit_up", "is_limit_down"])
    suspended = _read_date_set_by_instrument(bundle / "suspended_days.h5")
    st_days = _read_date_set_by_instrument(bundle / "st_stock_days.h5")
    status = daily_bar[["trade_date", "instrument_id", "close", "limit_up", "limit_down"]].copy()
    status["is_suspended"] = status.apply(
        lambda row: row["trade_date"] in suspended.get(str(row["instrument_id"]), set()), axis=1
    )
    status["is_st"] = status.apply(lambda row: row["trade_date"] in st_days.get(str(row["instrument_id"]), set()), axis=1)
    close = pd.to_numeric(status["close"], errors="coerce")
    limit_up = pd.to_numeric(status["limit_up"], errors="coerce")
    limit_down = pd.to_numeric(status["limit_down"], errors="coerce")
    status["is_limit_up"] = close.notna() & limit_up.notna() & (close >= limit_up)
    status["is_limit_down"] = close.notna() & limit_down.notna() & (close <= limit_down)
    return status[["trade_date", "instrument_id", "is_suspended", "is_st", "is_limit_up", "is_limit_down"]]


def _read_corporate_actions(bundle: Path, instrument_records: list[dict[str, Any]]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    import h5py

    action_files = {
        "dividend": bundle / "dividends.h5",
        "split": bundle / "split_factor.h5",
        "ex_cum_factor": bundle / "ex_cum_factor.h5",
    }
    for event_type, path in action_files.items():
        if not path.exists():
            continue
        with h5py.File(path, "r") as handle:
            for record in instrument_records:
                order_book_id = str(record["order_book_id"])
                if order_book_id not in handle:
                    continue
                frame = pd.DataFrame(handle[order_book_id][:])
                if frame.empty:
                    continue
                for _, row in frame.iterrows():
                    payload = {
                        "instrument_id": order_book_id,
                        "rqalpha_code": order_book_id,
                        "qlib_code": _rqalpha_to_qlib_code(order_book_id),
                        "event_type": event_type,
                    }
                    for column, value in row.items():
                        payload[column] = _json_safe_value(value)
                    rows.append(payload)
    if not rows:
        return pd.DataFrame(columns=["instrument_id", "rqalpha_code", "qlib_code", "event_type"])
    return pd.DataFrame(rows)


def _read_date_set_by_instrument(path: Path) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    if not path.exists():
        return result
    import h5py

    with h5py.File(path, "r") as handle:
        for order_book_id in handle.keys():
            result[order_book_id] = {_date_token_to_iso(value) for value in handle[order_book_id][:]}
    return result


def _factor_values_for_dates(path: Path, order_book_id: str, dates: list[str]) -> list[float]:
    if not path.exists():
        return [1.0] * len(dates)
    import h5py

    with h5py.File(path, "r") as handle:
        if order_book_id not in handle:
            return [1.0] * len(dates)
        frame = pd.DataFrame(handle[order_book_id][:])
    if frame.empty or "start_date" not in frame or "ex_cum_factor" not in frame:
        return [1.0] * len(dates)
    frame["start_date"] = frame["start_date"].map(_date_token_to_iso)
    frame = frame.sort_values("start_date")
    factors: list[float] = []
    pointer = 0
    current = 1.0
    records = frame[["start_date", "ex_cum_factor"]].to_dict("records")
    for date in dates:
        while pointer < len(records) and str(records[pointer]["start_date"]) <= date:
            current = float(records[pointer]["ex_cum_factor"])
            pointer += 1
        factors.append(current)
    return factors


def _rqalpha_to_qlib_code(order_book_id: str) -> str:
    code, _, exchange = order_book_id.partition(".")
    if exchange == "XSHG":
        return f"SH{code}"
    if exchange == "XSHE":
        return f"SZ{code}"
    return order_book_id


def _date_token_to_iso(value: Any) -> str:
    if pd.isna(value):
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if isinstance(value, (int, np.integer)):
        if int(value) == 0:
            return ""
        text = str(int(value))
    elif isinstance(value, (float, np.floating)) and np.isfinite(value) and float(value).is_integer():
        if int(value) == 0:
            return ""
        text = str(int(value))
    else:
        text = str(value)
    if text in {"", "0000-00-00", "NaT"}:
        return text
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        return text
    if len(text) == 14 and text.isdigit():
        text = text[:8]
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return str(np.datetime_as_string(np.datetime64(value), unit="D"))


def _clean_date(value: Any) -> str | None:
    text = _date_token_to_iso(value)
    return None if text in {"", "0000-00-00", "NaT"} else text


def _json_safe_value(value: Any) -> Any:
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, bytes):
        return value.decode("utf-8")
    if pd.isna(value):
        return None
    return value


def _write_qlib_feature_bin(
    rows: pd.DataFrame,
    calendar_index: dict[str, int],
    field: str,
    output_path: Path,
) -> None:
    indexed_rows = rows.dropna(subset=["trade_date"]).copy()
    indexed_rows["calendar_index"] = indexed_rows["trade_date"].astype(str).map(calendar_index)
    indexed_rows = indexed_rows.dropna(subset=["calendar_index"]).sort_values("calendar_index")
    if indexed_rows.empty:
        values = np.array([0.0], dtype="<f4")
        values.tofile(output_path)
        return

    start = int(indexed_rows["calendar_index"].iloc[0])
    end = int(indexed_rows["calendar_index"].iloc[-1])
    values = np.full(end - start + 1, np.nan, dtype="<f4")
    for _, row in indexed_rows.iterrows():
        values[int(row["calendar_index"]) - start] = np.float32(row[field])
    payload = np.concatenate([np.array([float(start)], dtype="<f4"), values])
    payload.tofile(output_path)
