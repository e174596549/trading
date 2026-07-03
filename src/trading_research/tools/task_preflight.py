from __future__ import annotations

import argparse
import json
from pathlib import Path

from trading_research.utils.task_protocol import build_performance_precheck_plan


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成长任务小范围性能预检命令和 tail -f 监控信息。")
    parser.add_argument("--task-type", required=True, choices=["data", "train", "predict", "backtest"])
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--sample-start", required=True)
    parser.add_argument("--sample-end", required=True)
    parser.add_argument("--max-instruments", type=int, default=50)
    parser.add_argument("--log-dir", default="artifacts/logs")
    parser.add_argument("--output")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    plan = build_performance_precheck_plan(
        task_type=args.task_type,
        experiment_id=args.experiment_id,
        sample_start=args.sample_start,
        sample_end=args.sample_end,
        max_instruments=args.max_instruments,
        log_dir=args.log_dir,
    )
    payload = plan.to_dict()
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
