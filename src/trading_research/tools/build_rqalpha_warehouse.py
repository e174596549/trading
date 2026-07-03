from __future__ import annotations

import argparse
import json

from trading_research.data_pipeline.rqalpha_bundle import build_rqalpha_warehouse_snapshot


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="从 RQAlpha bundle 抽取当前项目 Parquet warehouse。")
    parser.add_argument("--bundle-dir", default="/Users/liuyuan/.rqalpha/bundle")
    parser.add_argument("--field-mapping", default="config/data_sources/rqalpha_to_warehouse_field_mapping.yml")
    parser.add_argument("--output-dir", default="data/warehouse/rqalpha_derived")
    parser.add_argument("--instrument-type", action="append", dest="instrument_types", default=None)
    parser.add_argument("--max-instruments", type=int, default=None, help="调试或 smoke test 时限制证券数量；正式抽取不传。")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = build_rqalpha_warehouse_snapshot(
        bundle_dir=args.bundle_dir,
        output_dir=args.output_dir,
        field_mapping_path=args.field_mapping,
        instrument_types=tuple(args.instrument_types or ("CS", "INDX", "ETF", "LOF", "Fund", "Future")),
        max_instruments=args.max_instruments,
    )
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
