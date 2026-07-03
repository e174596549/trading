from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import re
from pathlib import Path
from typing import Any


VALID_MVP_STAGES = {"MVP-0", "MVP-1", "MVP-2", "PLATFORM"}
REQUIRED_QUANT_CHECKS = (
    "pit_alignment",
    "signal_trade_date_alignment",
    "train_valid_test_split",
    "rolling_processor_fit_window",
    "historical_stock_pool_membership",
    "survivorship_bias",
    "full_sample_standardization",
    "cost_assumption",
    "overfitting_sensitivity",
)


def slugify(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip())
    return slug.strip("-").lower()


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def make_experiment_id(
    strategy_name: str,
    model_name: str,
    feature_set: str,
    label_name: str,
    stock_pool: str,
    rebalance_mode: str,
    run_timestamp: str | None = None,
) -> str:
    parts = [
        strategy_name,
        model_name,
        feature_set,
        label_name,
        stock_pool,
        rebalance_mode,
        run_timestamp or utc_timestamp(),
    ]
    return "__".join(slugify(part) for part in parts if part)


@dataclass(frozen=True)
class ExperimentMetadata:
    experiment_id: str
    strategy_name: str
    model_name: str
    feature_set: str
    label_name: str
    stock_pool: str
    rebalance_mode: str
    mvp_stage: str
    created_at_utc: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    data_version: str | None = None
    qlib_config_path: str | None = None
    rqalpha_config_path: str | None = None
    score_hash: str | None = None
    target_weight_hash: str | None = None
    result_path: str | None = None
    git_commit: str | None = None
    quant_checklist: list[dict[str, Any]] | None = None
    frozen_artifact_source: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.mvp_stage not in VALID_MVP_STAGES:
            raise ValueError(f"unsupported mvp_stage: {self.mvp_stage}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def write_json(self, path: str | Path) -> None:
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_metadata(
    strategy_name: str,
    model_name: str,
    feature_set: str,
    label_name: str,
    stock_pool: str,
    rebalance_mode: str,
    mvp_stage: str,
    run_timestamp: str | None = None,
    **kwargs: Any,
) -> ExperimentMetadata:
    experiment_id = make_experiment_id(
        strategy_name=strategy_name,
        model_name=model_name,
        feature_set=feature_set,
        label_name=label_name,
        stock_pool=stock_pool,
        rebalance_mode=rebalance_mode,
        run_timestamp=run_timestamp,
    )
    return ExperimentMetadata(
        experiment_id=experiment_id,
        strategy_name=strategy_name,
        model_name=model_name,
        feature_set=feature_set,
        label_name=label_name,
        stock_pool=stock_pool,
        rebalance_mode=rebalance_mode,
        mvp_stage=mvp_stage,
        **kwargs,
    )


@dataclass(frozen=True)
class QuantChecklistResult:
    ok: bool
    unresolved_checks: tuple[str, ...]
    missing_checks: tuple[str, ...]


@dataclass(frozen=True)
class FrozenArtifactSource:
    source_project_root: str
    strategy_dir: str
    manifest_path: str
    manifest_sha256: str
    model_path: str
    signal_path: str
    signal_sha256: str
    label: str
    source_run_id: str
    stock_pool: str
    benchmark: str
    signal_shift_days: int
    excluded_source_dirs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["excluded_source_dirs"] = list(self.excluded_source_dirs)
        return data


def build_default_quant_checklist(status: str = "pending") -> list[dict[str, Any]]:
    return [
        {
            "check_id": check_id,
            "status": status,
            "note": "",
        }
        for check_id in REQUIRED_QUANT_CHECKS
    ]


def validate_quant_checklist(checklist: list[dict[str, Any]] | None) -> QuantChecklistResult:
    rows = checklist or []
    by_id = {str(row.get("check_id")): row for row in rows}
    missing = tuple(check_id for check_id in REQUIRED_QUANT_CHECKS if check_id not in by_id)
    unresolved = tuple(
        check_id
        for check_id in REQUIRED_QUANT_CHECKS
        if check_id in by_id and str(by_id[check_id].get("status")) not in {"pass", "not_applicable"}
    )
    return QuantChecklistResult(ok=not missing and not unresolved, unresolved_checks=unresolved, missing_checks=missing)


def validate_frozen_artifact_source(source: FrozenArtifactSource | dict[str, Any] | None) -> tuple[str, ...]:
    if source is None:
        return ("frozen_artifact_source_missing",)
    payload = source.to_dict() if isinstance(source, FrozenArtifactSource) else source
    required = {
        "source_project_root",
        "strategy_dir",
        "manifest_path",
        "manifest_sha256",
        "model_path",
        "signal_path",
        "signal_sha256",
        "label",
        "source_run_id",
        "stock_pool",
        "benchmark",
        "signal_shift_days",
    }
    return tuple(sorted(field for field in required if payload.get(field) in {None, ""}))


def validate_review_readiness(metadata: ExperimentMetadata) -> dict[str, Any]:
    checklist = validate_quant_checklist(metadata.quant_checklist)
    source_missing = validate_frozen_artifact_source(metadata.frozen_artifact_source)
    return {
        "ok": checklist.ok and not source_missing,
        "quant_checklist": {
            "ok": checklist.ok,
            "unresolved_checks": list(checklist.unresolved_checks),
            "missing_checks": list(checklist.missing_checks),
        },
        "frozen_artifact_source_missing_fields": list(source_missing),
    }
