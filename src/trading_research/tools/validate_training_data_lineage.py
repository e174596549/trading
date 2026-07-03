from __future__ import annotations

import argparse
import json
from pathlib import Path

from trading_research.qlib_research.training_data_lineage import (
    load_active_snapshot,
    load_training_metadata,
    validate_latest_training_data_lineage,
    validate_training_data_lineage,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="校验 Qlib 训练 provider 与 RQAlpha 回测 bundle 的数据源血缘一致性。")
    parser.add_argument("metadata", help="训练实验元数据 YAML/JSON 文件。")
    parser.add_argument("--active-snapshot", help="可选：每日更新晋升后的 active snapshot JSON。")
    parser.add_argument("--target-latest-trade-date", help="可选：已确认目标最新交易日，格式 YYYY-MM-DD。")
    parser.add_argument("--output", help="可选：写出校验结果 JSON。")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    metadata = load_training_metadata(args.metadata)
    if args.active_snapshot:
        active_snapshot = load_active_snapshot(args.active_snapshot)
        result = validate_latest_training_data_lineage(
            metadata,
            active_snapshot=active_snapshot,
            target_latest_trade_date=args.target_latest_trade_date,
        )
    else:
        result = validate_training_data_lineage(metadata)
    payload = result.to_dict()
    if args.output:
        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
