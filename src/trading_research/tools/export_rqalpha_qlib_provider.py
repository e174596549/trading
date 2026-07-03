from __future__ import annotations

import argparse
import json

from trading_research.data_pipeline.rqalpha_bundle import export_warehouse_to_qlib_provider


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="将 RQAlpha 血缘 warehouse 导出为 Qlib provider/Qlib bin。")
    parser.add_argument("--warehouse-dir", default="data/warehouse/rqalpha_derived")
    parser.add_argument("--provider-dir", default="data/qlib_bin/rqalpha_derived")
    parser.add_argument(
        "--field",
        action="append",
        dest="fields",
        default=None,
        help="要导出的 Qlib 字段；不传时使用 open/high/low/close/volume/money/factor/vwap。",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = export_warehouse_to_qlib_provider(
        warehouse_dir=args.warehouse_dir,
        provider_dir=args.provider_dir,
        required_fields=tuple(args.fields or ("open", "high", "low", "close", "volume", "money", "factor", "vwap")),
    )
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
