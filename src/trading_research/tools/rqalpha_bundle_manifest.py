from __future__ import annotations

import argparse
import json

from trading_research.data_pipeline.rqalpha_bundle import build_rqalpha_bundle_manifest, write_json


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成 RQAlpha bundle 文件级和覆盖级 manifest。")
    parser.add_argument("--bundle-dir", default="/Users/liuyuan/.rqalpha/bundle")
    parser.add_argument("--benchmark", default="000300.XSHG")
    parser.add_argument("--output", default="artifacts/data_sources/rqalpha_bundle_manifest.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    manifest = build_rqalpha_bundle_manifest(bundle_dir=args.bundle_dir, benchmark=args.benchmark)
    write_json(manifest, args.output)
    print(
        json.dumps(
            {
                "output": args.output,
                "rqalpha_bundle_manifest_sha256": manifest["rqalpha_bundle_manifest_sha256"],
                "calendar": manifest["trading_calendar"],
                "stock_count": manifest["instruments"]["stock_count"],
                "benchmark": manifest["benchmark"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
