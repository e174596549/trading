from __future__ import annotations

import argparse
import json

from trading_research.bridge.frozen_top5 import FrozenTop5Config, build_frozen_top5_hold5_portfolio


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="构建冻结 high-vol Top5 holdN 目标权重。")
    parser.add_argument(
        "--score-path",
        default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/score/normalized_score.parquet",
    )
    parser.add_argument(
        "--gate-state-path", default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/high_vol_gate_state.csv"
    )
    parser.add_argument(
        "--coverage-report-path",
        default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/rqalpha_data_coverage_report.csv",
    )
    parser.add_argument("--calendar-path", default="~/.rqalpha/bundle/trading_dates.npy")
    parser.add_argument("--daily-status-path", default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--topk", type=int, default=5)
    parser.add_argument("--holding-period", type=int, default=5)
    parser.add_argument("--portfolio-version", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    portfolio_version = args.portfolio_version or f"frozen-alpha-high-vol-v1-csi300-csi500-hold{args.holding_period}"
    output_dir = args.output_dir or f"data/bridge/{portfolio_version}/portfolio"
    result = build_frozen_top5_hold5_portfolio(
        score_path=args.score_path,
        high_vol_gate_state_path=args.gate_state_path,
        rqalpha_coverage_report_path=args.coverage_report_path,
        calendar_path=args.calendar_path,
        output_dir=output_dir,
        daily_status_path=args.daily_status_path,
        config=FrozenTop5Config(
            portfolio_version=portfolio_version,
            topk=args.topk,
            holding_period=args.holding_period,
        ),
    )
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
