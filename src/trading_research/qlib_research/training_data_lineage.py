from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml


class TrainingDataLineageError(ValueError):
    pass


@dataclass(frozen=True)
class TrainingDataLineageGate:
    ok: bool
    reason: str
    quasi_trading_scope_allowed: bool
    training_manifest_sha256: str | None
    backtest_manifest_sha256: str | None
    provider_kind: str | None
    required_metadata_fields: tuple[str, ...]
    missing_metadata_fields: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LatestTrainingDataLineageGate:
    ok: bool
    reason: str
    latest_scope_declared: bool
    base_gate: dict[str, Any]
    target_latest_trade_date: str | None
    active_latest_trade_date: str | None
    training_latest_trade_date: str | None
    active_manifest_sha256: str | None
    training_manifest_sha256: str | None
    active_warehouse_snapshot_id: str | None
    training_warehouse_snapshot_id: str | None
    active_qlib_provider_export_id: str | None
    training_qlib_provider_export_id: str | None
    update_audit_path: str | None
    missing_metadata_fields: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


REQUIRED_TRAINING_LINEAGE_FIELDS = (
    "training_provider.provider_kind",
    "training_provider.provider_id",
    "training_provider.rqalpha_bundle_manifest_sha256",
    "training_provider.warehouse_snapshot_id",
    "training_provider.qlib_provider_export_id",
    "backtest_bundle.rqalpha_bundle_manifest_sha256",
)

REQUIRED_PROVIDER_KIND = "rqalpha_derived_qlib_provider"
LEGACY_TUSHARE_QLIB_PROVIDER_PATH = "/Users/liuyuan/.qlib/qlib_data/cn_tushare_300_500_data"
LATEST_TRAINING_METADATA_FIELDS = (
    "training_provider.latest_trade_date",
    "training_provider.active_manifest_sha256",
    "training_provider.active_warehouse_snapshot_id",
    "training_provider.active_qlib_provider_export_id",
    "daily_update.audit_path",
)


def load_training_metadata(path: str | Path) -> dict[str, Any]:
    payload = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TrainingDataLineageError("training_metadata_must_be_mapping")
    return payload


def validate_training_data_lineage(metadata: dict[str, Any]) -> TrainingDataLineageGate:
    missing = tuple(field for field in REQUIRED_TRAINING_LINEAGE_FIELDS if _get_nested(metadata, field) in {None, ""})
    provider_kind = _get_nested(metadata, "training_provider.provider_kind")
    training_manifest = _get_nested(metadata, "training_provider.rqalpha_bundle_manifest_sha256")
    backtest_manifest = _get_nested(metadata, "backtest_bundle.rqalpha_bundle_manifest_sha256")

    if missing:
        return TrainingDataLineageGate(
            ok=False,
            reason="missing_training_data_lineage_metadata",
            quasi_trading_scope_allowed=False,
            training_manifest_sha256=training_manifest,
            backtest_manifest_sha256=backtest_manifest,
            provider_kind=provider_kind,
            required_metadata_fields=REQUIRED_TRAINING_LINEAGE_FIELDS,
            missing_metadata_fields=missing,
        )

    if _contains_legacy_provider_reference(metadata):
        return TrainingDataLineageGate(
            ok=False,
            reason="legacy_tushare_qlib_provider_forbidden",
            quasi_trading_scope_allowed=False,
            training_manifest_sha256=training_manifest,
            backtest_manifest_sha256=backtest_manifest,
            provider_kind=provider_kind,
            required_metadata_fields=REQUIRED_TRAINING_LINEAGE_FIELDS,
            missing_metadata_fields=(),
        )

    if provider_kind != REQUIRED_PROVIDER_KIND:
        return TrainingDataLineageGate(
            ok=False,
            reason="training_provider_not_rqalpha_derived",
            quasi_trading_scope_allowed=False,
            training_manifest_sha256=training_manifest,
            backtest_manifest_sha256=backtest_manifest,
            provider_kind=provider_kind,
            required_metadata_fields=REQUIRED_TRAINING_LINEAGE_FIELDS,
            missing_metadata_fields=(),
        )

    if training_manifest != backtest_manifest:
        return TrainingDataLineageGate(
            ok=False,
            reason="rqalpha_bundle_manifest_mismatch",
            quasi_trading_scope_allowed=False,
            training_manifest_sha256=training_manifest,
            backtest_manifest_sha256=backtest_manifest,
            provider_kind=provider_kind,
            required_metadata_fields=REQUIRED_TRAINING_LINEAGE_FIELDS,
            missing_metadata_fields=(),
        )

    return TrainingDataLineageGate(
        ok=True,
        reason="same_rqalpha_bundle_lineage",
        quasi_trading_scope_allowed=True,
        training_manifest_sha256=training_manifest,
        backtest_manifest_sha256=backtest_manifest,
        provider_kind=provider_kind,
        required_metadata_fields=REQUIRED_TRAINING_LINEAGE_FIELDS,
        missing_metadata_fields=(),
    )


def load_active_snapshot(path: str | Path) -> dict[str, Any]:
    payload = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TrainingDataLineageError("active_snapshot_must_be_mapping")
    return payload


def validate_latest_training_data_lineage(
    metadata: dict[str, Any],
    active_snapshot: dict[str, Any] | None,
    target_latest_trade_date: str | None = None,
) -> LatestTrainingDataLineageGate:
    base_gate = validate_training_data_lineage(metadata)
    latest_declared = _latest_scope_declared(metadata)
    base_payload = base_gate.to_dict()
    if not latest_declared:
        return LatestTrainingDataLineageGate(
            ok=base_gate.ok,
            reason="latest_scope_not_declared",
            latest_scope_declared=False,
            base_gate=base_payload,
            target_latest_trade_date=target_latest_trade_date,
            active_latest_trade_date=None,
            training_latest_trade_date=_get_nested(metadata, "training_provider.latest_trade_date"),
            active_manifest_sha256=None,
            training_manifest_sha256=base_gate.training_manifest_sha256,
            active_warehouse_snapshot_id=None,
            training_warehouse_snapshot_id=_get_nested(metadata, "training_provider.warehouse_snapshot_id"),
            active_qlib_provider_export_id=None,
            training_qlib_provider_export_id=_get_nested(metadata, "training_provider.qlib_provider_export_id"),
            update_audit_path=_get_nested(metadata, "daily_update.audit_path"),
            missing_metadata_fields=(),
        )
    if not base_gate.ok:
        return _latest_gate_result(
            ok=False,
            reason=f"base_lineage_failed:{base_gate.reason}",
            metadata=metadata,
            active_snapshot=active_snapshot,
            base_payload=base_payload,
            target_latest_trade_date=target_latest_trade_date,
            missing=(),
        )
    if active_snapshot is None:
        return _latest_gate_result(
            ok=False,
            reason="active_snapshot_required",
            metadata=metadata,
            active_snapshot=None,
            base_payload=base_payload,
            target_latest_trade_date=target_latest_trade_date,
            missing=(),
        )

    missing = tuple(field for field in LATEST_TRAINING_METADATA_FIELDS if _get_nested(metadata, field) in {None, ""})
    if missing:
        return _latest_gate_result(
            ok=False,
            reason="missing_latest_training_metadata",
            metadata=metadata,
            active_snapshot=active_snapshot,
            base_payload=base_payload,
            target_latest_trade_date=target_latest_trade_date,
            missing=missing,
        )

    active_latest = active_snapshot.get("latest_trade_date")
    training_latest = _get_nested(metadata, "training_provider.latest_trade_date")
    active_manifest = active_snapshot.get("active_manifest_sha256")
    active_warehouse = active_snapshot.get("active_warehouse_snapshot_id")
    active_provider = active_snapshot.get("active_qlib_provider_export_id")
    training_manifest = _get_nested(metadata, "training_provider.active_manifest_sha256")
    training_warehouse = _get_nested(metadata, "training_provider.active_warehouse_snapshot_id")
    training_provider = _get_nested(metadata, "training_provider.active_qlib_provider_export_id")

    if target_latest_trade_date and (not active_latest or active_latest < target_latest_trade_date):
        reason = "active_snapshot_lagged_target_latest_trade_date"
        ok = False
    elif active_latest != training_latest:
        reason = "training_latest_trade_date_not_active"
        ok = False
    elif active_manifest != training_manifest:
        reason = "training_active_manifest_mismatch"
        ok = False
    elif active_warehouse != training_warehouse:
        reason = "training_active_warehouse_mismatch"
        ok = False
    elif active_provider != training_provider:
        reason = "training_active_provider_mismatch"
        ok = False
    else:
        reason = "latest_active_snapshot_lineage_valid"
        ok = True

    return _latest_gate_result(
        ok=ok,
        reason=reason,
        metadata=metadata,
        active_snapshot=active_snapshot,
        base_payload=base_payload,
        target_latest_trade_date=target_latest_trade_date,
        missing=(),
    )


def _get_nested(payload: dict[str, Any], dotted: str) -> Any:
    current: Any = payload
    for part in dotted.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def _latest_scope_declared(metadata: dict[str, Any]) -> bool:
    return bool(
        metadata.get("uses_latest_data")
        or metadata.get("data_freshness_policy") == "latest"
        or _get_nested(metadata, "training_provider.data_freshness_policy") == "latest"
    )


def _latest_gate_result(
    ok: bool,
    reason: str,
    metadata: dict[str, Any],
    active_snapshot: dict[str, Any] | None,
    base_payload: dict[str, Any],
    target_latest_trade_date: str | None,
    missing: tuple[str, ...],
) -> LatestTrainingDataLineageGate:
    return LatestTrainingDataLineageGate(
        ok=ok,
        reason=reason,
        latest_scope_declared=True,
        base_gate=base_payload,
        target_latest_trade_date=target_latest_trade_date,
        active_latest_trade_date=active_snapshot.get("latest_trade_date") if active_snapshot else None,
        training_latest_trade_date=_get_nested(metadata, "training_provider.latest_trade_date"),
        active_manifest_sha256=active_snapshot.get("active_manifest_sha256") if active_snapshot else None,
        training_manifest_sha256=_get_nested(metadata, "training_provider.active_manifest_sha256")
        or _get_nested(metadata, "training_provider.rqalpha_bundle_manifest_sha256"),
        active_warehouse_snapshot_id=active_snapshot.get("active_warehouse_snapshot_id") if active_snapshot else None,
        training_warehouse_snapshot_id=_get_nested(metadata, "training_provider.active_warehouse_snapshot_id")
        or _get_nested(metadata, "training_provider.warehouse_snapshot_id"),
        active_qlib_provider_export_id=active_snapshot.get("active_qlib_provider_export_id") if active_snapshot else None,
        training_qlib_provider_export_id=_get_nested(metadata, "training_provider.active_qlib_provider_export_id")
        or _get_nested(metadata, "training_provider.qlib_provider_export_id"),
        update_audit_path=_get_nested(metadata, "daily_update.audit_path"),
        missing_metadata_fields=missing,
    )


def _contains_legacy_provider_reference(value: Any) -> bool:
    if isinstance(value, dict):
        return any(_contains_legacy_provider_reference(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_contains_legacy_provider_reference(item) for item in value)
    return LEGACY_TUSHARE_QLIB_PROVIDER_PATH in str(value)
