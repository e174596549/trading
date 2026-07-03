from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from trading_research.data_pipeline.daily_update import (
    build_daily_update_acceptance_report,
    execute_rqalpha_update_bundle,
    expand_config_value,
    load_daily_update_config,
    plan_daily_update,
    promote_active_snapshot,
    refresh_candidate_snapshot,
    run_rqalpha_check_bundle,
    validate_post_update_bundle,
    write_daily_update_report,
)
from trading_research.data_pipeline.rqalpha_bundle import build_rqalpha_bundle_manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="执行 RQAlpha 每日数据更新 dry-run、候选快照刷新和 active 晋升。")
    parser.add_argument("--config", default="config/data_sources/rqalpha_daily_update.example.yml")
    parser.add_argument("--bundle-dir", default=None)
    parser.add_argument("--benchmark", default=None)
    parser.add_argument("--target-latest-trade-date", default=None)
    parser.add_argument("--credential-source", default=None)
    parser.add_argument("--python-executable", default=sys.executable)
    parser.add_argument("--compression", default=None, choices=("true", "false"))
    parser.add_argument("--concurrency", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true", help="兼容选项；默认即为 dry-run，不执行联网更新。")
    parser.add_argument("--execute-bundle-update", action="store_true", help="显式执行 RQAlpha update-bundle；默认只 dry-run。")
    parser.add_argument("--run-check-bundle", action="store_true", help="兼容选项；正式更新后默认会运行 RQAlpha check-bundle。")
    parser.add_argument("--skip-check-bundle", action="store_true", help="调试时跳过更新后 check-bundle；正式验收不要使用。")
    parser.add_argument("--refresh-snapshot", action="store_true", help="生成候选 warehouse 和 Qlib provider。")
    parser.add_argument("--promote-active", action="store_true", help="候选快照 smoke 通过后晋升 active snapshot。")
    parser.add_argument("--field-mapping", default=None)
    parser.add_argument("--warehouse-dir", default=None)
    parser.add_argument("--provider-dir", default=None)
    parser.add_argument("--active-snapshot", default=None)
    parser.add_argument("--log-dir", default=None)
    parser.add_argument("--report-json", default=None)
    parser.add_argument("--report-md", default=None)
    parser.add_argument("--max-instruments", type=int, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = _load_config_if_exists(args.config)
    bundle_dir = _arg_or_config(args.bundle_dir, config, "bundle_dir", "/Users/liuyuan/.rqalpha/bundle")
    benchmark = _arg_or_config(args.benchmark, config, "benchmark", "000300.XSHG")
    credential_source = _arg_or_config(args.credential_source, config, "rqdatac_credential_source", "rqdatac_default_config")
    compression = _bool_arg_or_config(args.compression, config, "compression", True)
    concurrency = int(_arg_or_config(args.concurrency, config, "concurrency", 1))
    field_mapping = _arg_or_config(
        args.field_mapping,
        config,
        "field_mapping_path",
        "config/data_sources/rqalpha_to_warehouse_field_mapping.yml",
    )
    warehouse_dir = _arg_or_config(args.warehouse_dir, config, "candidate_warehouse_dir", "data/warehouse/rqalpha_derived_candidate")
    provider_dir = _arg_or_config(args.provider_dir, config, "candidate_provider_dir", "data/qlib_bin/rqalpha_derived_candidate")
    active_snapshot = _arg_or_config(args.active_snapshot, config, "active_snapshot_path", "artifacts/data_updates/active_snapshot.json")
    log_dir = Path(_arg_or_config(args.log_dir, config, "log_dir", "artifacts/data_updates/logs"))
    report_json = _arg_or_config(args.report_json, config, "report_json", "artifacts/data_updates/rqalpha_daily_update_report.json")
    report_md = _arg_or_config(args.report_md, config, "report_md", "artifacts/data_updates/rqalpha_daily_update_report.md")

    dry_run = plan_daily_update(
        bundle_dir=bundle_dir,
        target_latest_trade_date=args.target_latest_trade_date,
        credential_source=credential_source,
        benchmark=benchmark,
    )
    update_execution = execute_rqalpha_update_bundle(
        bundle_dir=bundle_dir,
        execute=args.execute_bundle_update,
        python_executable=args.python_executable,
        compression=compression,
        concurrency=concurrency,
        credential_source=credential_source,
        log_path=log_dir / "rqalpha_update_bundle.json",
    )

    post_update_validation = None
    candidate_snapshot: dict[str, Any] | None = None
    promotion = None
    if args.execute_bundle_update:
        check_result = None
        if args.run_check_bundle or not args.skip_check_bundle:
            check_result = run_rqalpha_check_bundle(
                bundle_dir=bundle_dir,
                python_executable=args.python_executable,
                log_path=log_dir / "rqalpha_check_bundle.json",
            )
        post_update_validation = validate_post_update_bundle(
            bundle_dir=bundle_dir,
            target_latest_trade_date=dry_run.target_latest_trade_date,
            check_bundle_result=check_result,
            benchmark=benchmark,
        )

    if args.refresh_snapshot:
        manifest = build_rqalpha_bundle_manifest(bundle_dir=bundle_dir, benchmark=benchmark)
        candidate_snapshot = refresh_candidate_snapshot(
            bundle_dir=bundle_dir,
            warehouse_dir=warehouse_dir,
            provider_dir=provider_dir,
            field_mapping_path=field_mapping,
            manifest=manifest,
            max_instruments=args.max_instruments,
        )
        promotion = promote_active_snapshot(
            candidate_snapshot=candidate_snapshot,
            active_snapshot_path=active_snapshot,
            audit_path=report_json,
            promote=args.promote_active,
        )

    report = build_daily_update_acceptance_report(
        dry_run=dry_run,
        update_execution=update_execution,
        post_update_validation=post_update_validation,
        candidate_snapshot=candidate_snapshot,
        promotion=promotion,
    )
    write_daily_update_report(report, report_json, report_md)
    print(
        json.dumps(
            {
                "status": report["status"],
                "report_json": report_json,
                "report_md": report_md,
                "current_latest_trade_date": dry_run.current_latest_trade_date,
                "target_latest_trade_date": dry_run.target_latest_trade_date,
                "active_snapshot": active_snapshot if promotion and promotion.promoted else None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if report["status"] in {"dry_run", "candidate_snapshot_ready", "passed", "bundle_updated"} else 2


def _load_config_if_exists(path: str) -> dict[str, Any]:
    config_path = Path(path)
    if not config_path.exists():
        return {}
    return load_daily_update_config(config_path)


def _arg_or_config(value: Any, config: dict[str, Any], key: str, default: Any) -> Any:
    if value is not None:
        return value
    if key in config and config[key] is not None:
        expanded = expand_config_value(config[key])
        if isinstance(expanded, str) and "${" in expanded:
            return default
        return expanded
    return default


def _bool_arg_or_config(value: str | None, config: dict[str, Any], key: str, default: bool) -> bool:
    raw = _arg_or_config(value, config, key, default)
    if isinstance(raw, bool):
        return raw
    return str(raw).lower() in {"1", "true", "yes", "y"}


if __name__ == "__main__":
    raise SystemExit(main())
