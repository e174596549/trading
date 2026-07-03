from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import numpy as np
import yaml

from trading_research.data_pipeline.rqalpha_bundle import (
    REQUIRED_BUNDLE_FILES,
    RQAlphaBundleError,
    build_rqalpha_bundle_manifest,
    build_rqalpha_warehouse_snapshot,
    export_warehouse_to_qlib_provider,
    validate_rqalpha_derived_qlib_provider,
    write_json,
)
from trading_research.utils.hashing import sha256_bytes


DAILY_UPDATE_DEFAULT_REQUIRED_FILES = (
    "stocks.h5",
    "indexes.h5",
    "trading_dates.npy",
    "instruments.pk",
    "suspended_days.h5",
    "st_stock_days.h5",
    "dividends.h5",
    "split_factor.h5",
    "ex_cum_factor.h5",
)


class DailyUpdateError(ValueError):
    pass


@dataclass(frozen=True)
class DailyUpdateDryRun:
    ok: bool
    reason: str
    bundle_dir: str
    current_latest_trade_date: str | None
    target_latest_trade_date: str | None
    missing_trade_dates: tuple[str, ...]
    expected_files: tuple[str, ...]
    credential_required: bool
    credential_source: str
    network_required: bool
    rqalpha_bundle_manifest_sha256: str
    coverage: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["missing_trade_dates"] = list(self.missing_trade_dates)
        payload["expected_files"] = list(self.expected_files)
        return payload


@dataclass(frozen=True)
class CommandExecutionResult:
    executed: bool
    command: tuple[str, ...]
    command_redacted: tuple[str, ...]
    cwd: str
    started_at_utc: str | None
    finished_at_utc: str | None
    exit_code: int | None
    stdout: str
    stderr: str
    log_path: str | None
    credential_source: str

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["command"] = list(self.command)
        payload["command_redacted"] = list(self.command_redacted)
        return payload


@dataclass(frozen=True)
class BundlePostUpdateValidation:
    ok: bool
    reason: str
    latest_trade_date: str | None
    target_latest_trade_date: str | None
    rqalpha_bundle_manifest_sha256: str
    required_file_records: dict[str, Any]
    day_bar_coverage: dict[str, Any]
    check_bundle: dict[str, Any] | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ActiveSnapshotPromotion:
    ok: bool
    reason: str
    active_snapshot_path: str
    promoted: bool
    previous_active_snapshot_sha256: str | None
    active_snapshot_sha256: str | None
    snapshot: dict[str, Any] | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_daily_update_config(path: str | Path) -> dict[str, Any]:
    payload = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise DailyUpdateError("daily_update_config_must_be_mapping")
    section = payload.get("daily_update", payload)
    if not isinstance(section, dict):
        raise DailyUpdateError("daily_update_section_must_be_mapping")
    return section


def expand_config_value(value: Any) -> Any:
    if isinstance(value, str):
        return os.path.expandvars(value)
    return value


def plan_daily_update(
    bundle_dir: str | Path,
    target_latest_trade_date: str | None = None,
    credential_source: str = "rqdatac_default_config",
    network_required: bool = True,
    benchmark: str = "000300.XSHG",
) -> DailyUpdateDryRun:
    manifest = build_rqalpha_bundle_manifest(bundle_dir=bundle_dir, benchmark=benchmark)
    calendar = manifest["trading_calendar"]
    trading_dates = _read_manifest_calendar_dates(manifest)
    coverage = inspect_bundle_coverage(bundle_dir)
    current_latest = _effective_latest_trade_date(manifest, coverage)
    target = target_latest_trade_date or current_latest
    missing_trade_dates = _missing_trade_dates(trading_dates, current_latest, target)
    ok = bool(manifest["required_file_presence_ok"] and current_latest)
    reason = "daily_update_ready" if ok else "daily_update_bundle_incomplete"
    return DailyUpdateDryRun(
        ok=ok,
        reason=reason,
        bundle_dir=str(Path(bundle_dir)),
        current_latest_trade_date=current_latest,
        target_latest_trade_date=target,
        missing_trade_dates=tuple(missing_trade_dates),
        expected_files=DAILY_UPDATE_DEFAULT_REQUIRED_FILES,
        credential_required=True,
        credential_source=credential_source,
        network_required=network_required,
        rqalpha_bundle_manifest_sha256=manifest["rqalpha_bundle_manifest_sha256"],
        coverage=coverage,
    )


def execute_rqalpha_update_bundle(
    bundle_dir: str | Path,
    execute: bool,
    python_executable: str | Path = sys.executable,
    compression: bool = True,
    concurrency: int = 1,
    credential_source: str = "rqdatac_default_config",
    log_path: str | Path | None = None,
    timeout_seconds: int = 3600,
) -> CommandExecutionResult:
    cli_root = rqalpha_data_bundle_cli_root(bundle_dir)
    command = (
        str(python_executable),
        "-m",
        "rqalpha",
        "update-bundle",
        "-d",
        str(cli_root),
        "--compression",
        "true" if compression else "false",
        "-c",
        str(concurrency),
    )
    if not execute:
        return CommandExecutionResult(
            executed=False,
            command=command,
            command_redacted=command,
            cwd=str(Path.cwd()),
            started_at_utc=None,
            finished_at_utc=None,
            exit_code=None,
            stdout="",
            stderr="",
            log_path=str(log_path) if log_path else None,
            credential_source=credential_source,
        )

    started = datetime.now(timezone.utc).isoformat()
    completed = subprocess.run(
        command,
        cwd=str(Path.cwd()),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout_seconds,
        check=False,
    )
    finished = datetime.now(timezone.utc).isoformat()
    result = CommandExecutionResult(
        executed=True,
        command=command,
        command_redacted=command,
        cwd=str(Path.cwd()),
        started_at_utc=started,
        finished_at_utc=finished,
        exit_code=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        log_path=str(log_path) if log_path else None,
        credential_source=credential_source,
    )
    _write_command_log(result, log_path)
    return result


def run_rqalpha_check_bundle(
    bundle_dir: str | Path,
    python_executable: str | Path = sys.executable,
    log_path: str | Path | None = None,
    timeout_seconds: int = 600,
) -> CommandExecutionResult:
    cli_root = rqalpha_data_bundle_cli_root(bundle_dir)
    command = (str(python_executable), "-m", "rqalpha", "check-bundle", "-d", str(cli_root))
    started = datetime.now(timezone.utc).isoformat()
    completed = subprocess.run(
        command,
        cwd=str(Path.cwd()),
        input="no\n",
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout_seconds,
        check=False,
    )
    finished = datetime.now(timezone.utc).isoformat()
    result = CommandExecutionResult(
        executed=True,
        command=command,
        command_redacted=command,
        cwd=str(Path.cwd()),
        started_at_utc=started,
        finished_at_utc=finished,
        exit_code=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        log_path=str(log_path) if log_path else None,
        credential_source="not_required",
    )
    _write_command_log(result, log_path)
    return result


def validate_post_update_bundle(
    bundle_dir: str | Path,
    target_latest_trade_date: str | None,
    check_bundle_result: CommandExecutionResult | dict[str, Any] | None,
    benchmark: str = "000300.XSHG",
) -> BundlePostUpdateValidation:
    manifest = build_rqalpha_bundle_manifest(bundle_dir=bundle_dir, benchmark=benchmark)
    coverage = inspect_bundle_coverage(bundle_dir)
    latest = _effective_latest_trade_date(manifest, coverage)
    target = target_latest_trade_date or latest
    check_payload = _command_result_to_dict(check_bundle_result) if check_bundle_result is not None else None

    if not manifest["required_file_presence_ok"]:
        ok = False
        reason = "required_bundle_files_missing"
    elif target and latest and latest < target:
        ok = False
        reason = "calendar_latest_trade_date_lagged"
    elif not _day_bar_file_covers_target(coverage.get("stocks.h5", {}), target):
        ok = False
        reason = "stocks_day_bar_missing_latest_trade_date"
    elif not _day_bar_file_covers_target(coverage.get("indexes.h5", {}), target):
        ok = False
        reason = "indexes_day_bar_missing_latest_trade_date"
    elif check_payload is not None and not _check_bundle_output_ok(check_payload):
        ok = False
        reason = "rqalpha_check_bundle_failed"
    else:
        ok = True
        reason = "post_update_bundle_valid"

    required_records = {
        name: manifest["required_files"].get(name)
        for name in DAILY_UPDATE_DEFAULT_REQUIRED_FILES
        if name in manifest["required_files"]
    }
    return BundlePostUpdateValidation(
        ok=ok,
        reason=reason,
        latest_trade_date=latest,
        target_latest_trade_date=target,
        rqalpha_bundle_manifest_sha256=manifest["rqalpha_bundle_manifest_sha256"],
        required_file_records=required_records,
        day_bar_coverage={key: coverage.get(key, {}) for key in ("stocks.h5", "indexes.h5")},
        check_bundle=check_payload,
    )


def refresh_candidate_snapshot(
    bundle_dir: str | Path,
    warehouse_dir: str | Path,
    provider_dir: str | Path,
    field_mapping_path: str | Path,
    manifest: dict[str, Any] | None = None,
    max_instruments: int | None = None,
) -> dict[str, Any]:
    manifest_payload = manifest or build_rqalpha_bundle_manifest(bundle_dir)
    warehouse_result = build_rqalpha_warehouse_snapshot(
        bundle_dir=bundle_dir,
        output_dir=warehouse_dir,
        field_mapping_path=field_mapping_path,
        manifest=manifest_payload,
        max_instruments=max_instruments,
    )
    provider_result = export_warehouse_to_qlib_provider(warehouse_dir=warehouse_dir, provider_dir=provider_dir)
    smoke_result = validate_rqalpha_derived_qlib_provider(provider_dir)
    latest_trade_date = manifest_payload["trading_calendar"].get("end_date")
    return {
        "latest_trade_date": latest_trade_date,
        "manifest": manifest_payload,
        "warehouse": warehouse_result.to_dict(),
        "qlib_provider": provider_result.to_dict(),
        "provider_smoke": smoke_result.to_dict(),
    }


def promote_active_snapshot(
    candidate_snapshot: dict[str, Any],
    active_snapshot_path: str | Path,
    audit_path: str | Path,
    promote: bool,
) -> ActiveSnapshotPromotion:
    smoke = candidate_snapshot.get("provider_smoke", {})
    if not smoke.get("ok"):
        return ActiveSnapshotPromotion(
            ok=False,
            reason="provider_smoke_not_passed",
            active_snapshot_path=str(active_snapshot_path),
            promoted=False,
            previous_active_snapshot_sha256=_file_sha_or_none(active_snapshot_path),
            active_snapshot_sha256=None,
            snapshot=None,
        )
    manifest = candidate_snapshot["manifest"]
    warehouse = candidate_snapshot["warehouse"]
    provider = candidate_snapshot["qlib_provider"]
    snapshot = {
        "promoted_at_utc": datetime.now(timezone.utc).isoformat(),
        "latest_trade_date": candidate_snapshot.get("latest_trade_date"),
        "active_manifest_sha256": manifest["rqalpha_bundle_manifest_sha256"],
        "active_warehouse_snapshot_id": warehouse["warehouse_snapshot_id"],
        "active_qlib_provider_export_id": provider["qlib_provider_export_id"],
        "rqalpha_bundle_path": manifest["bundle_path"],
        "warehouse_dir": warehouse["warehouse_dir"],
        "provider_dir": provider["provider_dir"],
        "daily_update_audit_path": str(audit_path),
        "manifest_path": str(Path(warehouse["warehouse_dir"]) / "rqalpha_source_manifest.json"),
        "warehouse_metadata_path": warehouse["metadata_path"],
        "provider_metadata_path": provider["metadata_path"],
    }
    snapshot_sha = sha256_bytes(json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    if not promote:
        return ActiveSnapshotPromotion(
            ok=True,
            reason="candidate_snapshot_ready_not_promoted",
            active_snapshot_path=str(active_snapshot_path),
            promoted=False,
            previous_active_snapshot_sha256=_file_sha_or_none(active_snapshot_path),
            active_snapshot_sha256=snapshot_sha,
            snapshot=snapshot,
        )

    output = Path(active_snapshot_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    previous_sha = _file_sha_or_none(output)
    tmp = output.with_suffix(output.suffix + ".tmp")
    tmp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(output)
    return ActiveSnapshotPromotion(
        ok=True,
        reason="active_snapshot_promoted",
        active_snapshot_path=str(output),
        promoted=True,
        previous_active_snapshot_sha256=previous_sha,
        active_snapshot_sha256=snapshot_sha,
        snapshot=snapshot,
    )


def build_daily_update_acceptance_report(
    dry_run: DailyUpdateDryRun,
    update_execution: CommandExecutionResult,
    post_update_validation: BundlePostUpdateValidation | None,
    candidate_snapshot: dict[str, Any] | None,
    promotion: ActiveSnapshotPromotion | None,
) -> dict[str, Any]:
    status = "dry_run"
    if update_execution.executed:
        status = "bundle_update_failed" if update_execution.exit_code != 0 else "bundle_updated"
    if post_update_validation is not None and not post_update_validation.ok:
        status = "post_update_validation_failed"
    if candidate_snapshot is not None:
        status = "candidate_snapshot_ready" if candidate_snapshot.get("provider_smoke", {}).get("ok") else "candidate_snapshot_failed"
    if promotion is not None and promotion.promoted:
        status = "passed" if promotion.ok else "active_promotion_failed"
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "dry_run": dry_run.to_dict(),
        "update_execution": update_execution.to_dict(),
        "post_update_validation": post_update_validation.to_dict() if post_update_validation else None,
        "candidate_snapshot": candidate_snapshot,
        "active_promotion": promotion.to_dict() if promotion else None,
        "recovery": {
            "active_snapshot_unchanged_when_not_promoted": True,
            "rerun_dry_run": "trading-rqalpha-daily-update --dry-run",
            "manual_check": "trading-rqalpha-daily-update --dry-run --target-latest-trade-date <YYYY-MM-DD>",
        },
    }


def render_daily_update_markdown(report: dict[str, Any]) -> str:
    dry_run = report["dry_run"]
    validation = report.get("post_update_validation") or {}
    promotion = report.get("active_promotion") or {}
    candidate = report.get("candidate_snapshot") or {}
    smoke = candidate.get("provider_smoke") or {}
    lines = [
        "# RQAlpha 每日数据更新验收报告",
        "",
        "## 结论",
        "",
        f"- 状态：{report['status']}",
        f"- 当前最新交易日：{dry_run.get('current_latest_trade_date')}",
        f"- 目标最新交易日：{dry_run.get('target_latest_trade_date')}",
        f"- RQAlpha manifest：`{dry_run.get('rqalpha_bundle_manifest_sha256')}`",
        f"- 更新命令已执行：{report['update_execution'].get('executed')}",
        f"- active snapshot 已晋升：{promotion.get('promoted', False)}",
        "",
        "## Bundle 校验",
        "",
        f"- 校验结果：{validation.get('reason', 'dry-run 未执行更新后校验')}",
        f"- 更新后最新交易日：{validation.get('latest_trade_date')}",
        f"- Provider smoke：{smoke.get('reason', '未生成候选 provider')}",
        "",
        "## 恢复说明",
        "",
        "- 若状态不是 `passed`，active snapshot 保持为更新前版本或未晋升候选版本。",
        "- 重新 dry-run：`trading-rqalpha-daily-update --dry-run`",
        "- 正式更新前确认 RQDatac 凭证、网络、目标交易日和日志目录。",
    ]
    return "\n".join(lines) + "\n"


def write_daily_update_report(report: dict[str, Any], json_path: str | Path, markdown_path: str | Path) -> None:
    write_json(report, json_path)
    output = Path(markdown_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_daily_update_markdown(report), encoding="utf-8")


def inspect_bundle_coverage(bundle_dir: str | Path) -> dict[str, Any]:
    bundle = Path(bundle_dir)
    return {
        "stocks.h5": _inspect_hdf5_date_coverage(bundle / "stocks.h5", preferred_fields=("datetime",)),
        "indexes.h5": _inspect_hdf5_date_coverage(bundle / "indexes.h5", preferred_fields=("datetime",)),
        "suspended_days.h5": _inspect_hdf5_date_coverage(bundle / "suspended_days.h5", preferred_fields=()),
        "st_stock_days.h5": _inspect_hdf5_date_coverage(bundle / "st_stock_days.h5", preferred_fields=()),
        "dividends.h5": _inspect_hdf5_date_coverage(bundle / "dividends.h5", preferred_fields=("ex_dividend_date", "announcement_date")),
        "split_factor.h5": _inspect_hdf5_date_coverage(bundle / "split_factor.h5", preferred_fields=("ex_date",)),
        "ex_cum_factor.h5": _inspect_hdf5_date_coverage(bundle / "ex_cum_factor.h5", preferred_fields=("start_date",)),
    }


def rqalpha_data_bundle_cli_root(bundle_dir: str | Path) -> Path:
    path = Path(bundle_dir).expanduser()
    return path.parent if path.name == "bundle" else path


def _inspect_hdf5_date_coverage(path: Path, preferred_fields: tuple[str, ...]) -> dict[str, Any]:
    if not path.exists():
        return {"available": False, "path": str(path), "dataset_count": 0, "earliest_date": None, "latest_date": None}
    try:
        import h5py
    except ImportError as exc:
        return {"available": False, "path": str(path), "error": f"h5py_unavailable:{exc}"}

    dataset_count = 0
    empty_dataset_count = 0
    earliest: str | None = None
    latest: str | None = None
    sample_lagging: list[dict[str, Any]] = []
    dataset_latest_dates: dict[str, str | None] = {}
    with h5py.File(path, "r") as handle:
        for name in handle.keys():
            dataset_count += 1
            values = _dataset_date_values(handle[name], preferred_fields)
            if not values:
                empty_dataset_count += 1
                dataset_latest_dates[name] = None
                continue
            dataset_start = min(values)
            dataset_end = max(values)
            dataset_latest_dates[name] = dataset_end
            earliest = dataset_start if earliest is None or dataset_start < earliest else earliest
            latest = dataset_end if latest is None or dataset_end > latest else latest
    if latest is not None:
        for name, dataset_latest in dataset_latest_dates.items():
            if dataset_latest != latest and len(sample_lagging) < 5:
                sample_lagging.append({"dataset": name, "latest_date": dataset_latest})
    return {
        "available": True,
        "path": str(path),
        "dataset_count": dataset_count,
        "empty_dataset_count": empty_dataset_count,
        "earliest_date": earliest,
        "latest_date": latest,
        "datasets_at_latest_count": sum(1 for value in dataset_latest_dates.values() if value == latest),
        "datasets_lagging_count": sum(1 for value in dataset_latest_dates.values() if value != latest),
        "sample_lagging_datasets": sample_lagging,
    }


def _dataset_date_values(dataset: Any, preferred_fields: tuple[str, ...]) -> list[str]:
    length = len(dataset)
    if length == 0:
        return []
    dtype = getattr(dataset, "dtype", None)
    if dtype is not None and dtype.names:
        date_field = next((field for field in preferred_fields if field in dtype.names), None)
        if date_field is None:
            date_field = next((field for field in ("datetime", "date", "start_date", "ex_date") if field in dtype.names), None)
        if date_field is None:
            return []
        first_value = dataset[0][date_field]
        last_value = dataset[length - 1][date_field]
    else:
        first_value = dataset[0]
        last_value = dataset[length - 1]
    result = [_date_token_to_iso(value) for value in (first_value, last_value)]
    return [value for value in result if value and value not in {"0000-00-00", "NaT"}]


def _date_token_to_iso(value: Any) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if value is None:
        return ""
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
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        return text
    if len(text) == 14 and text.isdigit():
        text = text[:8]
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    try:
        return str(np.datetime_as_string(np.datetime64(value), unit="D"))
    except Exception:
        return text


def _read_manifest_calendar_dates(manifest: dict[str, Any]) -> list[str]:
    calendar = manifest.get("trading_calendar", {})
    start = calendar.get("start_date")
    end = calendar.get("end_date")
    if not start or not end:
        return []
    bundle_path = Path(manifest["bundle_path"])
    trading_dates_path = bundle_path / "trading_dates.npy"
    if not trading_dates_path.exists():
        return []
    return [_date_token_to_iso(value) for value in np.load(trading_dates_path, allow_pickle=True).tolist()]


def _missing_trade_dates(calendar_dates: list[str], current_latest: str | None, target_latest: str | None) -> list[str]:
    if not current_latest or not target_latest:
        return []
    return [date for date in calendar_dates if current_latest < date <= target_latest]


def _effective_latest_trade_date(manifest: dict[str, Any], coverage: dict[str, Any]) -> str | None:
    candidates = [
        manifest.get("trading_calendar", {}).get("end_date"),
        coverage.get("stocks.h5", {}).get("latest_date"),
        coverage.get("indexes.h5", {}).get("latest_date"),
    ]
    usable = [str(value) for value in candidates if value]
    return min(usable) if usable else None


def _day_bar_file_covers_target(coverage: dict[str, Any], target: str | None) -> bool:
    if not target:
        return True
    latest = coverage.get("latest_date")
    return bool(latest and latest >= target)


def _check_bundle_output_ok(payload: dict[str, Any]) -> bool:
    stdout = str(payload.get("stdout", ""))
    stderr = str(payload.get("stderr", ""))
    output = stdout + stderr
    return payload.get("exit_code") == 0 and "good bundle" in output


def _command_result_to_dict(result: CommandExecutionResult | dict[str, Any]) -> dict[str, Any]:
    if isinstance(result, CommandExecutionResult):
        return result.to_dict()
    return result


def _write_command_log(result: CommandExecutionResult, log_path: str | Path | None) -> None:
    if not log_path:
        return
    output = Path(log_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _file_sha_or_none(path: str | Path) -> str | None:
    file_path = Path(path)
    if not file_path.exists():
        return None
    from trading_research.utils.hashing import sha256_file

    return sha256_file(file_path)
