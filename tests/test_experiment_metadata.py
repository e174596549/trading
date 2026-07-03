import unittest

from trading_research.utils.experiment import (
    FrozenArtifactSource,
    build_default_quant_checklist,
    build_metadata,
    make_experiment_id,
    validate_quant_checklist,
    validate_review_readiness,
)


class ExperimentMetadataTest(unittest.TestCase):
    def test_make_experiment_id_contains_core_parts(self):
        experiment_id = make_experiment_id(
            strategy_name="frozen-alpha-high-vol-v1-csi300-csi500-hold5",
            model_name="frozen_signal",
            feature_set="csi300_csi500",
            label_name="LABEL5",
            stock_pool="csi300_csi500",
            rebalance_mode="hold5",
            run_timestamp="20260703T020000Z",
        )

        self.assertIn("frozen-alpha-high-vol-v1-csi300-csi500-hold5", experiment_id)
        self.assertTrue(experiment_id.endswith("20260703t020000z"))

    def test_metadata_records_mvp_stage(self):
        metadata = build_metadata(
            strategy_name="frozen-alpha-high-vol-v1-csi300-csi500-hold5",
            model_name="frozen_signal",
            feature_set="csi300_csi500",
            label_name="LABEL5",
            stock_pool="csi300_csi500",
            rebalance_mode="hold5",
            mvp_stage="MVP-0",
            run_timestamp="20260703T020000Z",
        )

        self.assertEqual(metadata.mvp_stage, "MVP-0")
        self.assertTrue(metadata.to_dict()["experiment_id"].endswith("20260703t020000z"))

    def test_quant_checklist_blocks_unresolved_review_items(self):
        checklist = build_default_quant_checklist(status="pending")

        result = validate_quant_checklist(checklist)

        self.assertFalse(result.ok)
        self.assertIn("pit_alignment", result.unresolved_checks)

    def test_review_readiness_requires_checklist_and_frozen_source(self):
        source = FrozenArtifactSource(
            source_project_root="/Users/liuyuan/Documents/qlib",
            strategy_dir="/Users/liuyuan/Documents/qlib/frozen_strategies/alpha_high_vol_v1_gen_003_018_6b83555d",
            manifest_path="MANIFEST.json",
            manifest_sha256="manifest_hash",
            model_path="models/model.pkl",
            signal_path="signals/gen_003_018_6b83555d_csi300_csi500_test.pkl",
            signal_sha256="signal_hash",
            label="LABEL5",
            source_run_id="20260614_120736_v3_phase1_alpha360_probe_label5",
            stock_pool="csi300_csi500",
            benchmark="SH000300",
            signal_shift_days=1,
            excluded_source_dirs=("data/local_cn_data",),
        )
        metadata = build_metadata(
            strategy_name="frozen-alpha-high-vol-v1-csi300-csi500-hold5",
            model_name="frozen_signal",
            feature_set="csi300_csi500",
            label_name="LABEL5",
            stock_pool="csi300_csi500",
            rebalance_mode="hold5",
            mvp_stage="MVP-1",
            run_timestamp="20260703T020000Z",
            quant_checklist=[{**row, "status": "pass"} for row in build_default_quant_checklist()],
            frozen_artifact_source=source.to_dict(),
        )

        readiness = validate_review_readiness(metadata)

        self.assertTrue(readiness["ok"])

    def test_review_readiness_reports_missing_frozen_source_fields(self):
        metadata = build_metadata(
            strategy_name="frozen-alpha-high-vol-v1-csi300-csi500-hold5",
            model_name="frozen_signal",
            feature_set="csi300_csi500",
            label_name="LABEL5",
            stock_pool="csi300_csi500",
            rebalance_mode="hold5",
            mvp_stage="MVP-1",
            run_timestamp="20260703T020000Z",
            quant_checklist=[{**row, "status": "pass"} for row in build_default_quant_checklist()],
            frozen_artifact_source={"signal_path": "signals/test.pkl"},
        )

        readiness = validate_review_readiness(metadata)

        self.assertFalse(readiness["ok"])
        self.assertIn("manifest_sha256", readiness["frozen_artifact_source_missing_fields"])


if __name__ == "__main__":
    unittest.main()
