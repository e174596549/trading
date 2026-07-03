from __future__ import annotations

import argparse
import json

from trading_research.analysis.frozen_backtest_report import build_first_validation_report, create_review_archive


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成冻结 high-vol Top5 hold5 首次回测验证报告。")
    parser.add_argument("--backtest-dir", default="artifacts/backtests/frozen-alpha-high-vol-v1-csi300-csi500-hold5")
    parser.add_argument(
        "--target-metadata",
        default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/portfolio/target_portfolio_metadata.json",
    )
    parser.add_argument("--output-dir", default="artifacts/reports/frozen-alpha-high-vol-v1-csi300-csi500-hold5")
    parser.add_argument("--qlib-daily-returns", default=None, help="可选：Qlib 侧日收益 CSV，用于生成 Qlib/RQAlpha 对账表。")
    parser.add_argument("--qlib-turnover", default=None, help="可选：Qlib 侧换手 CSV，用于对账表。")
    parser.add_argument("--reconciliation-diff-threshold", type=float, default=0.01)
    parser.add_argument("--archive-output", default=None, help="可选：生成可评审 zip 归档。")
    parser.add_argument(
        "--include-path",
        action="append",
        default=[],
        help="可选：额外纳入 review 归档的文件或目录，可重复传入。",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = build_first_validation_report(
        backtest_dir=args.backtest_dir,
        target_metadata_path=args.target_metadata,
        output_dir=args.output_dir,
        qlib_daily_returns_path=args.qlib_daily_returns,
        qlib_turnover_path=args.qlib_turnover,
        reconciliation_diff_threshold=args.reconciliation_diff_threshold,
    )
    archive = None
    if args.archive_output:
        default_includes = [
            "config",
            "src/trading_research",
            "tests",
            "openspec/changes/build-qlib-rqalpha-research-system",
            "README.md",
            "pyproject.toml",
            "requirements.txt",
        ]
        archive = create_review_archive(
            output_path=args.archive_output,
            include_paths=[args.backtest_dir, args.output_dir, args.target_metadata, *default_includes, *args.include_path],
        )
    print(
        json.dumps(
            {
                "report": result.report_path,
                "metrics": result.metrics_path,
                "daily_returns": result.daily_returns_path,
                "stock_contribution": result.stock_contribution_path,
                "qlib_rqalpha_reconciliation": result.qlib_rqalpha_reconciliation_path,
                "archive": archive.archive_path if archive else None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
