from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from trading_research.utils.hashing import sha256_bytes, sha256_file


class QlibProviderRegistryError(ValueError):
    pass


@dataclass(frozen=True)
class QlibProviderRegistry:
    provider_path: str
    exists: bool
    calendar_start: str | None
    calendar_end: str | None
    calendar_count: int
    calendar_sha256: str | None
    feature_dir_count: int
    instruments: dict[str, dict[str, Any]]
    source_project_path: str | None
    raw_source_path: str | None
    collected_at_utc: str
    external_input_not_committed: bool
    provider_fingerprint: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def write_json(self, path: str | Path) -> None:
        output = Path(path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@dataclass(frozen=True)
class ProviderSnapshotValidation:
    ok: bool
    reason: str
    calendar_tail: str | None
    expected_calendar_tail: str | None
    provider_fingerprint: str
    expected_provider_fingerprint: str | None


def collect_qlib_provider_registry(
    provider_path: str | Path,
    source_project_path: str | Path | None = None,
    raw_source_path: str | Path | None = None,
    collected_at_utc: str | None = None,
) -> QlibProviderRegistry:
    provider = Path(provider_path)
    if not provider.exists():
        raise QlibProviderRegistryError(f"qlib_provider_not_found:{provider}")

    calendar_path = provider / "calendars" / "day.txt"
    calendar_dates = _read_calendar_dates(calendar_path)
    features_dir = provider / "features"
    feature_dir_count = sum(1 for item in features_dir.iterdir() if item.is_dir()) if features_dir.exists() else 0
    instruments = _collect_instruments(provider / "instruments")

    fingerprint_payload = {
        "provider_path": str(provider),
        "calendar_start": calendar_dates[0] if calendar_dates else None,
        "calendar_end": calendar_dates[-1] if calendar_dates else None,
        "calendar_count": len(calendar_dates),
        "calendar_sha256": sha256_file(calendar_path) if calendar_path.exists() else None,
        "feature_dir_count": feature_dir_count,
        "instruments": instruments,
        "source_project_path": str(source_project_path) if source_project_path else None,
        "raw_source_path": str(raw_source_path) if raw_source_path else None,
    }
    provider_fingerprint = sha256_bytes(
        json.dumps(fingerprint_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )

    return QlibProviderRegistry(
        provider_path=str(provider),
        exists=True,
        calendar_start=calendar_dates[0] if calendar_dates else None,
        calendar_end=calendar_dates[-1] if calendar_dates else None,
        calendar_count=len(calendar_dates),
        calendar_sha256=fingerprint_payload["calendar_sha256"],
        feature_dir_count=feature_dir_count,
        instruments=instruments,
        source_project_path=str(source_project_path) if source_project_path else None,
        raw_source_path=str(raw_source_path) if raw_source_path else None,
        collected_at_utc=collected_at_utc or datetime.now(timezone.utc).isoformat(),
        external_input_not_committed=True,
        provider_fingerprint=provider_fingerprint,
    )


def validate_provider_snapshot(
    registry: QlibProviderRegistry,
    expected_calendar_tail: str | None = None,
    expected_provider_fingerprint: str | None = None,
) -> ProviderSnapshotValidation:
    if expected_calendar_tail and registry.calendar_end != expected_calendar_tail:
        return ProviderSnapshotValidation(
            ok=False,
            reason="qlib_provider_calendar_tail_drift",
            calendar_tail=registry.calendar_end,
            expected_calendar_tail=expected_calendar_tail,
            provider_fingerprint=registry.provider_fingerprint,
            expected_provider_fingerprint=expected_provider_fingerprint,
        )

    if expected_provider_fingerprint and registry.provider_fingerprint != expected_provider_fingerprint:
        return ProviderSnapshotValidation(
            ok=False,
            reason="qlib_provider_fingerprint_drift",
            calendar_tail=registry.calendar_end,
            expected_calendar_tail=expected_calendar_tail,
            provider_fingerprint=registry.provider_fingerprint,
            expected_provider_fingerprint=expected_provider_fingerprint,
        )

    return ProviderSnapshotValidation(
        ok=True,
        reason="qlib_provider_snapshot_valid",
        calendar_tail=registry.calendar_end,
        expected_calendar_tail=expected_calendar_tail,
        provider_fingerprint=registry.provider_fingerprint,
        expected_provider_fingerprint=expected_provider_fingerprint,
    )


def _read_calendar_dates(calendar_path: Path) -> list[str]:
    if not calendar_path.exists():
        return []
    return [line.strip() for line in calendar_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _collect_instruments(instruments_dir: Path) -> dict[str, dict[str, Any]]:
    if not instruments_dir.exists():
        return {}

    result: dict[str, dict[str, Any]] = {}
    for path in sorted(instruments_dir.glob("*.txt")):
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        result[path.name] = {
            "path": str(path),
            "row_count": len(lines),
            "sha256": sha256_file(path),
        }
    return result
