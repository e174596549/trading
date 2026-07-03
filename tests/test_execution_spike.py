from pathlib import Path
import tempfile
import unittest

from trading_research.tools.execution_spike import (
    build_execution_assumption,
    build_report,
    has_real_execution_evidence,
    inspect_execution_source,
    probe_bundle,
)


class ExecutionSpikeTest(unittest.TestCase):
    def test_missing_real_evidence_blocks_spike_pass(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)

            self.assertFalse(has_real_execution_evidence(output_dir))

    def test_real_evidence_requires_assumption_orders_trades_and_prices(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            for name in ("execution_assumption.yml", "orders.csv", "trades.csv", "prices.csv"):
                (output_dir / name).write_text("ok\n", encoding="utf-8")

            self.assertTrue(has_real_execution_evidence(output_dir))

    def test_bundle_probe_uses_file_presence_not_check_bundle_return_code(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            bundle_root = Path(temp_dir)
            result = probe_bundle(bundle_root, rqalpha_executable="/path/not/exist/rqalpha")

            self.assertFalse(result["day_bar_complete"])
            self.assertIn("stocks.h5", result["missing_required_day_bar_files"])

    def test_source_probe_detects_downgrade_and_smart_order_contract(self):
        result = inspect_execution_source(Path("rqalpha-master.zip"))

        self.assertTrue(result["daily_next_bar_downgrade_detected"])
        self.assertTrue(result["smart_order_allowed_phases_detected"]["OPEN_AUCTION"])
        self.assertTrue(result["smart_order_allowed_phases_detected"]["ON_BAR"])
        self.assertTrue(result["smart_order_return_mapping_detected"])

    def test_report_keeps_main_backtest_blocked_without_evidence(self):
        status = {
            "generated_at_utc": "2026-07-03T00:00:00+00:00",
            "execution_spike_passed": False,
            "real_execution_evidence_present": False,
            "cli_probe": {
                "rqalpha_executable": ".venv/bin/rqalpha",
                "help_path": "artifacts/execution_spike/rqalpha_cli_help.txt",
                "matching_type_short_available": True,
                "matching_type_long_available": True,
                "match_engine_short_available": False,
                "match_engine_long_available": False,
            },
            "bundle_probe": {
                "bundle_root": "/Users/liuyuan/.rqalpha",
                "bundle_dir_exists": False,
                "missing_required_day_bar_files": ["stocks.h5"],
                "rqalpha_check_bundle": {"stdout": "bundle's day bar is incomplete", "stderr": ""},
            },
            "source_probe": {
                "daily_next_bar_downgrade_detected": True,
                "daily_next_bar_downgrade_entry": "mod.py",
                "smart_order_allowed_phases_detected": {"OPEN_AUCTION": True, "ON_BAR": True},
                "smart_order_return_mapping_detected": True,
                "smart_order_denial_reason_names": ["suspended_buy", "limit_up_buy"],
                "smart_order_st_specific_denial_detected": False,
            },
        }

        report = build_report(status)

        self.assertIn("主回测准入：阻塞", report)
        self.assertIn("未生成正式 `execution_assumption.yml`", report)

    def test_execution_assumption_uses_allowed_open_auction_label(self):
        assumption = build_execution_assumption(Path("artifacts/execution_spike"))

        self.assertEqual(assumption["execution_label"], "t_plus_1_open_auction_verified")
        self.assertEqual(assumption["trigger_phase"], "OPEN_AUCTION")
        self.assertTrue(assumption["is_t_plus_1"])
        self.assertIn("orders", assumption["evidence_paths"])


if __name__ == "__main__":
    unittest.main()
