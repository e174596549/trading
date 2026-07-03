from __future__ import annotations

import argparse
import json
from pathlib import Path

from trading_research.data_pipeline.qlib_provider_registry import (
    collect_qlib_provider_registry,
    validate_provider_snapshot,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="注册当前项目生成的 RQAlpha 派生 Qlib provider 并生成轻量指纹。")
    parser.add_argument("--provider-path", default="data/qlib_bin/rqalpha_derived")
    parser.add_argument("--source-project-path", default=None)
    parser.add_argument("--raw-source-path", default=None)
    parser.add_argument("--expected-calendar-tail", default=None)
    parser.add_argument("--expected-provider-fingerprint", default=None)
    parser.add_argument("--output", default="artifacts/environment/qlib_data_source_registry.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    registry = collect_qlib_provider_registry(
        provider_path=args.provider_path,
        source_project_path=args.source_project_path,
        raw_source_path=args.raw_source_path,
    )
    validation = validate_provider_snapshot(
        registry=registry,
        expected_calendar_tail=args.expected_calendar_tail,
        expected_provider_fingerprint=args.expected_provider_fingerprint,
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {"registry": registry.to_dict(), "validation": validation.__dict__}
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if validation.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
