from __future__ import annotations

import argparse
import json
from pathlib import Path

from trading_research.qlib_research.score_export import ScoreExportMetadata, import_frozen_signal
from trading_research.utils.hashing import sha256_file


DEFAULT_SOURCE = (
    "/Users/liuyuan/Documents/qlib/frozen_strategies/alpha_high_vol_v1_gen_003_018_6b83555d/"
    "csi300_csi500_replay/signals/gen_003_018_6b83555d_csi300_csi500_test.pkl"
)
ORIGINAL_TEST_SOURCE = (
    "/Users/liuyuan/Documents/qlib/frozen_strategies/alpha_high_vol_v1_gen_003_018_6b83555d/"
    "signals/test/gen_003_018_6b83555d_label5_test.pkl"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="导入冻结 Qlib score 并归一化为标准 Parquet。")
    parser.add_argument(
        "--source-kind",
        choices=["csi300_csi500", "original_test"],
        default="csi300_csi500",
        help="冻结信号来源类型；original_test 用作对照输入，不作为主验证输入。",
    )
    parser.add_argument("--source", default=None, help="冻结 score pkl 路径。")
    parser.add_argument(
        "--output-dir",
        default=None,
        help="归一化 score 和元数据输出目录。",
    )
    parser.add_argument(
        "--reader-python",
        default="/Users/liuyuan/Documents/qlib/.venv/bin/python",
        help="当当前环境无法读取 pickle 时使用的只读转换 Python。",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    source_path = Path(args.source or default_source_for_kind(args.source_kind))
    output_dir = args.output_dir or default_output_dir_for_kind(args.source_kind)
    metadata = build_metadata_for_kind(args.source_kind, source_path)
    report = import_frozen_signal(
        source_path=source_path,
        output_dir=output_dir,
        metadata=metadata,
        reader_python=args.reader_python,
    )
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))


def default_source_for_kind(source_kind: str) -> str:
    return ORIGINAL_TEST_SOURCE if source_kind == "original_test" else DEFAULT_SOURCE


def default_output_dir_for_kind(source_kind: str) -> str:
    if source_kind == "original_test":
        return "data/bridge/frozen-alpha-high-vol-v1-original-test/score"
    return "data/bridge/frozen-alpha-high-vol-v1-csi300-csi500-hold5/score"


def build_metadata_for_kind(source_kind: str, source_path: Path) -> ScoreExportMetadata:
    if source_kind == "original_test":
        return ScoreExportMetadata(
            model_name="alpha_high_vol_v1",
            model_version="gen_003_018_6b83555d",
            train_start="source_run_recorded_in_archive",
            train_end="source_run_recorded_in_archive",
            valid_start="source_run_recorded_in_archive",
            valid_end="source_run_recorded_in_archive",
            label_name="LABEL5",
            feature_set="frozen_alpha_high_vol_v1_features",
            data_version="frozen_archive_original_test_signal__current_runtime_uses_rqalpha_derived_provider",
            recorder_id="20260614_120736_v3_phase1_alpha360_probe_label5",
            source_type="frozen_qlib_original_test_series",
            source_path=str(source_path),
            source_sha256=sha256_file(source_path),
            data_handler_source="source_run_recorded_in_archive",
            preprocess_source="not_recomputed_in_current_project",
            strategy_name="frozen-alpha-high-vol-v1-original-test",
            genome="gen_003_018_6b83555d",
            stock_pool="original_test",
        )
    return ScoreExportMetadata(
        model_name="alpha_high_vol_v1",
        model_version="gen_003_018_6b83555d",
        train_start="source_run_recorded_in_archive",
        train_end="source_run_recorded_in_archive",
        valid_start="source_run_recorded_in_archive",
        valid_end="source_run_recorded_in_archive",
        label_name="LABEL5",
        feature_set="frozen_alpha_high_vol_v1_features",
        data_version="frozen_archive_signal_source__current_runtime_uses_rqalpha_derived_provider",
        recorder_id="20260614_120736_v3_phase1_alpha360_probe_label5",
        source_type="frozen_qlib_series",
        source_path=str(source_path),
        source_sha256=sha256_file(source_path),
        data_handler_source="source_run_recorded_in_archive",
        preprocess_source="not_recomputed_in_current_project",
        strategy_name="frozen-alpha-high-vol-v1-csi300-csi500-hold5",
        genome="gen_003_018_6b83555d",
        stock_pool="csi300_csi500",
    )


if __name__ == "__main__":
    main()
