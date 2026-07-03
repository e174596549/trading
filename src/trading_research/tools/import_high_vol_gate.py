from __future__ import annotations

import argparse
import json
from pathlib import Path

from trading_research.bridge.high_vol_gate import (
    build_high_vol_gate_state,
    load_high_vol_gate,
    write_high_vol_gate_outputs,
)
from trading_research.data_pipeline.rqalpha_coverage import load_score_codes_and_dates


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="导入本地 q67 high-vol gate 并生成 signal_date 门控状态。")
    parser.add_argument(
        "--gate-path",
        default=(
            "/Users/liuyuan/Documents/qlib/strategy_research_experiments/"
            "ga_v3_high_vol_fixed_horizon_q67_2023_to_provider_tail/config/signals/high_vol_signal.csv"
        ),
    )
    parser.add_argument(
        "--score-path",
        default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/score/normalized_score.parquet",
    )
    parser.add_argument(
        "--output-csv",
        default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/high_vol_gate_state.csv",
    )
    parser.add_argument(
        "--metadata-json",
        default="data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/high_vol_gate_metadata.json",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _, signal_dates = load_score_codes_and_dates(args.score_path)
    gate, metadata = load_high_vol_gate(args.gate_path)
    gate_state = build_high_vol_gate_state(gate, signal_dates=signal_dates, metadata=metadata)
    write_high_vol_gate_outputs(gate_state, metadata, output_csv=args.output_csv, metadata_json=args.metadata_json)
    payload = {
        "output_csv": str(Path(args.output_csv)),
        "metadata_json": str(Path(args.metadata_json)),
        "row_count": int(len(gate_state)),
        "high_vol_signal_dates": int(gate_state["gate_value"].sum()),
        "cash_only_signal_dates": int((~gate_state["gate_value"]).sum()),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
