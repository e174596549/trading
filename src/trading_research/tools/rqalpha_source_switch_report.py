from __future__ import annotations

import argparse
import json
from pathlib import Path

from trading_research.data_pipeline.rqalpha_bundle import (
    RQAlphaQlibProviderExportResult,
    RQAlphaWarehouseBuildResult,
    build_rqalpha_bundle_manifest,
    build_source_switch_acceptance_report,
    validate_rqalpha_derived_qlib_provider,
    write_json,
    write_markdown_report,
)


LEGACY_PROVIDER_PATH = "/Users/liuyuan/.qlib/qlib_data/cn_tushare_300_500_data"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成 RQAlpha 数据源切换验收报告。")
    parser.add_argument("--bundle-dir", default="/Users/liuyuan/.rqalpha/bundle")
    parser.add_argument("--warehouse-metadata", default="data/warehouse/rqalpha_derived/warehouse_snapshot_metadata.json")
    parser.add_argument("--provider-metadata", default="data/qlib_bin/rqalpha_derived/rqalpha_derived_provider_metadata.json")
    parser.add_argument("--provider-dir", default="data/qlib_bin/rqalpha_derived")
    parser.add_argument("--report-json", default="artifacts/data_sources/rqalpha_source_switch_acceptance_report.json")
    parser.add_argument("--report-md", default="artifacts/data_sources/rqalpha_source_switch_acceptance_report.md")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    manifest = build_rqalpha_bundle_manifest(args.bundle_dir)
    warehouse = _load_warehouse_result(args.warehouse_metadata)
    provider = _load_provider_result(args.provider_metadata)
    smoke = validate_rqalpha_derived_qlib_provider(args.provider_dir)
    legacy_scan = _scan_current_project_for_legacy_provider(Path.cwd())
    report = build_source_switch_acceptance_report(manifest, warehouse, provider, smoke, legacy_scan)
    write_json(report, args.report_json)
    write_markdown_report("RQAlpha 数据源切换验收报告", _render_markdown(report), args.report_md)
    print(json.dumps({"report_json": args.report_json, "report_md": args.report_md, "status": report["status"]}, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 2


def _load_warehouse_result(path: str) -> RQAlphaWarehouseBuildResult:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    tables = payload["tables"]
    return RQAlphaWarehouseBuildResult(
        warehouse_dir=str(Path(path).parent),
        warehouse_snapshot_id=payload["warehouse_snapshot_id"],
        rqalpha_bundle_manifest_sha256=payload["rqalpha_bundle_manifest_sha256"],
        field_mapping_version=payload.get("field_mapping_version"),
        dim_instrument_path=tables["dim_instrument"]["path"],
        trading_calendar_path=tables["trading_calendar"]["path"],
        daily_bar_path=tables["daily_bar"]["path"],
        daily_status_path=tables["daily_status"]["path"],
        corporate_action_path=tables["corporate_action"]["path"],
        metadata_path=path,
        instrument_count=int(tables["dim_instrument"]["rows"]),
        trading_date_count=int(tables["trading_calendar"]["rows"]),
        daily_bar_rows=int(tables["daily_bar"]["rows"]),
        daily_status_rows=int(tables["daily_status"]["rows"]),
        corporate_action_rows=int(tables["corporate_action"]["rows"]),
    )


def _load_provider_result(path: str) -> RQAlphaQlibProviderExportResult:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    provider_dir = Path(payload["provider_dir"])
    return RQAlphaQlibProviderExportResult(
        provider_dir=str(provider_dir),
        qlib_provider_export_id=payload["qlib_provider_export_id"],
        rqalpha_bundle_manifest_sha256=payload["rqalpha_bundle_manifest_sha256"],
        warehouse_snapshot_id=payload["warehouse_snapshot_id"],
        field_mapping_version=payload.get("field_mapping_version"),
        adjustment_policy=str(payload.get("adjustment_policy") or ""),
        status_policy=str(payload.get("status_policy") or ""),
        calendar_path=str(provider_dir / "calendars" / "day.txt"),
        instrument_path=str(provider_dir / "instruments" / "all.txt"),
        metadata_path=path,
        feature_field_count=int(payload["feature_field_count"]),
        instrument_count=int(payload["instrument_count"]),
    )


def _scan_current_project_for_legacy_provider(root: Path) -> dict[str, object]:
    checked_suffixes = {".py", ".yml", ".yaml", ".toml", ".example"}
    matches: list[str] = []
    ignored_dirs = {".git", ".venv", "__pycache__", ".pytest_cache", "data", "artifacts", "openspec", "tests"}
    guard_files = {
        Path("src/trading_research/qlib_research/training_data_lineage.py"),
        Path("src/trading_research/tools/rqalpha_source_switch_report.py"),
    }
    for path in root.rglob("*"):
        if any(part in ignored_dirs for part in path.parts):
            continue
        if path.relative_to(root) in guard_files:
            continue
        if not path.is_file() or path.suffix not in checked_suffixes:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if LEGACY_PROVIDER_PATH in text:
            matches.append(str(path.relative_to(root)))
    return {"ok": not matches, "legacy_provider_path": LEGACY_PROVIDER_PATH, "matches": matches}


def _render_markdown(report: dict[str, object]) -> str:
    legacy = report["legacy_provider_cleanup"]
    provider = report["provider_smoke"]
    return f"""## 结论

- 状态：{report['status']}
- RQAlpha manifest：`{report['rqalpha_bundle_manifest_sha256']}`
- Warehouse snapshot：`{report['warehouse_snapshot_id']}`
- Qlib provider export：`{report['qlib_provider_export_id']}`

## 最小加载验证

- 结果：{provider['reason']}
- calendar 行数：{provider['calendar_count']}
- instrument 行数：{provider['instrument_count']}
- 缺失字段：{', '.join(provider['missing_fields']) if provider['missing_fields'] else '无'}

## 旧 Provider 清理扫描

- 旧路径：`{legacy['legacy_provider_path']}`
- 当前运行文件残留：{', '.join(legacy['matches']) if legacy['matches'] else '无'}
"""


if __name__ == "__main__":
    raise SystemExit(main())
