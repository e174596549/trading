import unittest

from trading_research.qlib_research.training_data_lineage import validate_training_data_lineage


class TrainingDataLineageTest(unittest.TestCase):
    def test_accepts_same_rqalpha_bundle_lineage_for_quasi_trading_scope(self):
        result = validate_training_data_lineage(
            {
                "training_provider": {
                    "provider_kind": "rqalpha_derived_qlib_provider",
                    "provider_id": "rqalpha-derived-provider",
                    "rqalpha_bundle_manifest_sha256": "same",
                    "warehouse_snapshot_id": "warehouse-1",
                    "qlib_provider_export_id": "qlib-export-1",
                },
                "backtest_bundle": {"rqalpha_bundle_manifest_sha256": "same"},
                "result_scope": "quasi_trading",
            }
        )

        self.assertTrue(result.ok)
        self.assertTrue(result.quasi_trading_scope_allowed)
        self.assertEqual(result.reason, "same_rqalpha_bundle_lineage")

    def test_blocks_legacy_provider_reference(self):
        result = validate_training_data_lineage(
            {
                "training_provider": {
                    "provider_kind": "rqalpha_derived_qlib_provider",
                    "provider_id": "legacy-provider",
                    "provider_uri": "/Users/liuyuan/.qlib/qlib_data/cn_tushare_300_500_data",
                    "rqalpha_bundle_manifest_sha256": "same",
                    "warehouse_snapshot_id": "warehouse-1",
                    "qlib_provider_export_id": "qlib-export-1",
                },
                "backtest_bundle": {"rqalpha_bundle_manifest_sha256": "same"},
            }
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "legacy_tushare_qlib_provider_forbidden")

    def test_blocks_non_rqalpha_derived_provider_and_manifest_mismatch(self):
        result = validate_training_data_lineage(
            {
                "training_provider": {
                    "provider_kind": "external_provider",
                    "provider_id": "external-provider",
                    "rqalpha_bundle_manifest_sha256": "same",
                    "warehouse_snapshot_id": "warehouse-1",
                    "qlib_provider_export_id": "qlib-export-1",
                },
                "backtest_bundle": {"rqalpha_bundle_manifest_sha256": "same"},
            }
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "training_provider_not_rqalpha_derived")

        rejected = validate_training_data_lineage(
            {
                "training_provider": {
                    "provider_kind": "rqalpha_derived_qlib_provider",
                    "provider_id": "rqalpha-derived-provider",
                    "rqalpha_bundle_manifest_sha256": "training",
                    "warehouse_snapshot_id": "warehouse-1",
                    "qlib_provider_export_id": "qlib-export-1",
                },
                "backtest_bundle": {"rqalpha_bundle_manifest_sha256": "backtest"},
            }
        )

        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.reason, "rqalpha_bundle_manifest_mismatch")


if __name__ == "__main__":
    unittest.main()
