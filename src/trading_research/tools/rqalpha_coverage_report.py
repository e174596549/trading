from __future__ import annotations

import argparse
import json
from pathlib import Path

from trading_research.data_pipeline.rqalpha_coverage import (
    build_rqalpha_data_coverage_report,
    load_score_codes_and_dates,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成冻结信号股票池的 RQAlpha 数据覆盖报告。")
    parser.add_argument(
        "--score-path",
        default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/score/normalized_score.parquet",
    )
    parser.add_argument("--stocks-h5", default="/Users/liuyuan/.rqalpha/bundle/stocks.h5")
    parser.add_argument("--indexes-h5", default="/Users/liuyuan/.rqalpha/bundle/indexes.h5")
    parser.add_argument("--benchmark-code", default="SH000300")
    parser.add_argument(
        "--output-csv",
        default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/rqalpha_data_coverage_report.csv",
    )
    parser.add_argument(
        "--summary-json",
        default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/rqalpha_data_coverage_summary.json",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    codes, dates = load_score_codes_and_dates(args.score_path)
    report, summary = build_rqalpha_data_coverage_report(
        qlib_codes=codes,
        required_trade_dates=dates,
        stocks_h5_path=args.stocks_h5,
        indexes_h5_path=args.indexes_h5,
        benchmark_code=args.benchmark_code,
    )
    output_csv = Path(args.output_csv)
    summary_json = Path(args.summary_json)
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    summary_json.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(output_csv, index=False)
    summary_json.write_text(json.dumps(summary.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(output_csv), "summary": summary.to_dict()}, ensure_ascii=False, indent=2))
    return 0 if summary.is_benchmark_available and summary.missing_instrument_count == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
