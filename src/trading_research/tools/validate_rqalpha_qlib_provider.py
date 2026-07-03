from __future__ import annotations

import argparse
import json
from pathlib import Path

from trading_research.data_pipeline.rqalpha_bundle import validate_rqalpha_derived_qlib_provider


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="校验 RQAlpha 派生 Qlib provider 的最小可读性。")
    parser.add_argument("--provider-dir", default="data/qlib_bin/rqalpha_derived")
    parser.add_argument("--output", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = validate_rqalpha_derived_qlib_provider(args.provider_dir)
    payload = result.to_dict()
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
