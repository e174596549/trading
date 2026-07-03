from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PerformancePrecheckPlan:
    task_type: str
    experiment_id: str
    sample_start: str
    sample_end: str
    max_instruments: int
    command: str
    log_path: str
    tail_command: str
    expected_outputs: tuple[str, ...]
    recovery_strategy: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["expected_outputs"] = list(self.expected_outputs)
        return data


@dataclass(frozen=True)
class CheckpointMetadata:
    experiment_id: str
    stage: str
    completed_steps: tuple[str, ...]
    pending_steps: tuple[str, ...]
    resume_command: str
    checkpoint_path: str
    updated_at_utc: str
    input_hashes: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["completed_steps"] = list(self.completed_steps)
        data["pending_steps"] = list(self.pending_steps)
        return data


def build_performance_precheck_plan(
    task_type: str,
    experiment_id: str,
    sample_start: str,
    sample_end: str,
    max_instruments: int,
    log_dir: str | Path,
    base_command: str | None = None,
) -> PerformancePrecheckPlan:
    log_path = str(Path(log_dir) / f"{experiment_id}.{task_type}.precheck.log")
    command = base_command or (
        "python -m trading_research.tools.task_preflight "
        f"--task-type {task_type} --experiment-id {experiment_id} "
        f"--sample-start {sample_start} --sample-end {sample_end} "
        f"--max-instruments {max_instruments} --log-dir {Path(log_dir)}"
    )
    return PerformancePrecheckPlan(
        task_type=task_type,
        experiment_id=experiment_id,
        sample_start=sample_start,
        sample_end=sample_end,
        max_instruments=max_instruments,
        command=command,
        log_path=log_path,
        tail_command=build_tail_command(log_path),
        expected_outputs=(
            "elapsed_seconds",
            "peak_memory_mb",
            "rows_processed",
            "estimated_full_run_seconds",
            "resume_command",
        ),
        recovery_strategy="复用 checkpoint 和已完成分区；输入哈希不一致时停止续跑。",
    )


def write_checkpoint_metadata(
    output_dir: str | Path,
    experiment_id: str,
    stage: str,
    completed_steps: list[str],
    pending_steps: list[str],
    resume_command: str,
    input_hashes: dict[str, str] | None = None,
) -> CheckpointMetadata:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    checkpoint_path = output / "checkpoint_metadata.json"
    metadata = CheckpointMetadata(
        experiment_id=experiment_id,
        stage=stage,
        completed_steps=tuple(completed_steps),
        pending_steps=tuple(pending_steps),
        resume_command=resume_command,
        checkpoint_path=str(checkpoint_path),
        updated_at_utc=datetime.now(timezone.utc).isoformat(),
        input_hashes=input_hashes or {},
    )
    checkpoint_path.write_text(json.dumps(metadata.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return metadata


def append_progress_log(
    log_path: str | Path,
    stage: str,
    completed: int,
    total: int,
    output_path: str | Path,
    started_at_utc: str | None = None,
    latest_trade_date: str | None = None,
    target_latest_trade_date: str | None = None,
    resume_command: str | None = None,
    failed_items: list[str] | None = None,
) -> dict[str, Any]:
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "logged_at_utc": datetime.now(timezone.utc).isoformat(),
        "started_at_utc": started_at_utc,
        "stage": stage,
        "completed": int(completed),
        "total": int(total),
        "progress_ratio": float(completed / total) if total else None,
        "output_path": str(output_path),
        "latest_trade_date": latest_trade_date,
        "target_latest_trade_date": target_latest_trade_date,
        "resume_command": resume_command,
        "failed_items": failed_items or [],
    }
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return record


def build_tail_command(log_path: str | Path) -> str:
    return f"tail -f {Path(log_path)}"
