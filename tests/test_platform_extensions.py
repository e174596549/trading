import json
import tempfile
from pathlib import Path
import unittest

import pandas as pd

from trading_research.analysis.exposure_audit import build_exposure_audit
from trading_research.analysis.frozen_baseline_reconciliation import build_frozen_baseline_reconciliation
from trading_research.bridge.portfolio_construction import build_topk_dropout, build_topk_equal_weight
from trading_research.bridge.score_neutralization import build_neutralized_scores
from trading_research.bridge.target_portfolio import validate_target_portfolio
from trading_research.data_pipeline.calendar import TradingCalendar
from trading_research.qlib_research.provider_export import (
    collect_warehouse_to_qlib_export_metadata,
    raise_if_export_not_ready,
)
from trading_research.qlib_research.score_diagnostics import build_score_diagnostics
from trading_research.utils.task_protocol import (
    append_progress_log,
    build_performance_precheck_plan,
    write_checkpoint_metadata,
)


class PlatformExtensionTest(unittest.TestCase):
    def test_collects_warehouse_to_qlib_export_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            warehouse = Path(temp_dir) / "warehouse"
            warehouse.mkdir()
            pd.DataFrame(
                {
                    "trade_date": ["2026-01-02", "2026-01-05"],
                    "instrument_id": ["000001.XSHE", "000001.XSHE"],
                    "qlib_code": ["SZ000001", "SZ000001"],
                    "open": [10.0, 10.5],
                    "high": [10.8, 11.2],
                    "low": [9.9, 10.2],
                    "close": [10.5, 11.0],
                    "volume": [100.0, 200.0],
                    "money": [1050.0, 2200.0],
                    "factor": [1.0, 1.0],
                    "vwap": [10.5, 11.0],
                }
            ).to_csv(warehouse / "daily_bar.csv", index=False)
            pd.DataFrame({"qlib_code": ["SZ000001"], "instrument_id": ["000001.XSHE"]}).to_csv(
                warehouse / "dim_instrument.csv", index=False
            )
            pd.DataFrame({"trade_date": ["2026-01-02", "2026-01-05"]}).to_csv(
                warehouse / "trading_calendar.csv", index=False
            )
            (warehouse / "warehouse_snapshot_metadata.json").write_text(
                json.dumps(
                    {
                        "rqalpha_bundle_manifest_sha256": "manifest",
                        "warehouse_snapshot_id": "warehouse-id",
                        "field_mapping_version": "mapping-v1",
                        "adjustment_policy": "post_adjusted",
                        "status_policy": "rqalpha_status",
                        "known_gaps": ["industry_missing"],
                    }
                ),
                encoding="utf-8",
            )

            metadata = collect_warehouse_to_qlib_export_metadata(warehouse, Path(temp_dir) / "provider")

        self.assertTrue(metadata.ok)
        self.assertEqual(metadata.date_start, "2026-01-02")
        self.assertEqual(metadata.date_end, "2026-01-05")
        self.assertEqual(metadata.rqalpha_bundle_manifest_sha256, "manifest")
        self.assertEqual(metadata.known_gaps, ("industry_missing",))
        raise_if_export_not_ready(metadata)

    def test_score_diagnostics_cover_ic_rank_ic_distribution_and_industry_concentration(self):
        scores = pd.DataFrame(
            {
                "signal_date": ["2026-01-02"] * 3 + ["2026-01-05"] * 2,
                "qlib_code": ["A", "B", "C", "A", "B"],
                "score": [3.0, 2.0, 1.0, 1.0, 2.0],
            }
        )
        labels = pd.DataFrame(
            {
                "signal_date": ["2026-01-02"] * 3 + ["2026-01-05"] * 2,
                "qlib_code": ["A", "B", "C", "A", "B"],
                "future_return": [0.03, 0.02, 0.01, 0.01, 0.03],
            }
        )
        universe = pd.DataFrame(
            {
                "signal_date": ["2026-01-02"] * 4 + ["2026-01-05"] * 3,
                "qlib_code": ["A", "B", "C", "D", "A", "B", "C"],
            }
        )
        industry = pd.DataFrame(
            {
                "signal_date": ["2026-01-02"] * 3 + ["2026-01-05"] * 2,
                "qlib_code": ["A", "B", "C", "A", "B"],
                "industry": ["bank", "bank", "tech", "bank", "tech"],
            }
        )

        diagnostics = build_score_diagnostics(scores, labels=labels, universe=universe, industry=industry, top_n=2)
        payload = diagnostics.to_dict()

        self.assertEqual(payload["row_count"], 5)
        self.assertEqual(payload["coverage"]["mode"], "against_universe")
        self.assertGreater(payload["coverage"]["missing_score_rows"], 0)
        self.assertTrue(payload["ic"]["available"])
        self.assertTrue(payload["rank_ic"]["available"])
        self.assertEqual(payload["score_distribution"]["count"], 5)
        self.assertTrue(payload["topn_industry_concentration"]["available"])

    def test_neutralizes_scores_using_only_signal_date_exposures(self):
        scores = pd.DataFrame(
            {
                "signal_date": ["2026-01-02"] * 4,
                "qlib_code": ["A", "B", "C", "D"],
                "score": [4.0, 2.0, 3.0, 1.0],
            }
        )
        exposures = pd.DataFrame(
            {
                "signal_date": ["2026-01-02"] * 4 + ["2026-01-05"],
                "qlib_code": ["A", "B", "C", "D", "A"],
                "industry": ["bank", "bank", "tech", "tech", "future_industry"],
                "market_cap": [100.0, 200.0, 150.0, 300.0, 999.0],
            }
        )

        result = build_neutralized_scores(scores, exposures)
        neutralized = result.scores

        self.assertIn("score_raw", neutralized.columns)
        self.assertIn("score_industry_neutral", neutralized.columns)
        self.assertIn("score_industry_size_neutral", neutralized.columns)
        self.assertNotIn("future_industry", set(neutralized["industry"]))
        grouped_mean = neutralized.groupby("industry")["score_industry_neutral"].mean().abs()
        self.assertTrue((grouped_mean < 1e-12).all())
        self.assertEqual(result.metadata["date_policy"], "merge_on_signal_date_only")

    def test_builds_topk_equal_weight_and_dropout_with_constraint_checks(self):
        calendar = TradingCalendar.from_dates(["2026-01-02", "2026-01-05"])
        scores = pd.DataFrame(
            {
                "signal_date": ["2026-01-02"] * 3,
                "trade_date": ["2026-01-05"] * 3,
                "rqalpha_code": ["A", "B", "C"],
                "score": [3.0, 2.0, 1.0],
                "is_tradeable": [True, True, True],
            }
        )

        topk = build_topk_equal_weight(scores, topk=2, cash_buffer=0.03, max_weight=0.4, rebalance_frequency="D")

        self.assertEqual(len(topk.target_weights), 2)
        self.assertAlmostEqual(float(topk.target_weights["target_weight"].max()), 0.4)
        self.assertEqual(topk.portfolio_state.iloc[0]["state_reason"], "max_weight_capped")
        issues = validate_target_portfolio(topk.target_weights, topk.portfolio_state, calendar, max_single_weight=0.3)
        self.assertIn(("target_weight", "single_weight_exceeds_limit"), {(i.field, i.reason) for i in issues})

        dropout_scores = pd.DataFrame(
            {
                "signal_date": ["2026-01-02"] * 5,
                "trade_date": ["2026-01-05"] * 5,
                "rqalpha_code": ["A", "B", "C", "D", "E"],
                "score": [5.0, 4.0, 3.0, 2.0, 1.0],
            }
        )
        current_holdings = pd.DataFrame({"rqalpha_code": ["C", "D", "E"], "current_weight": [0.2, 0.2, 0.2]})
        dropout = build_topk_dropout(dropout_scores, current_holdings, topk=3, n_drop=1, max_weight=0.5)

        self.assertEqual(set(dropout.target_weights["rqalpha_code"]), {"A", "C", "D"})
        self.assertEqual(dropout.metadata["sell_candidates"], ["E"])
        self.assertIn("sell_dropped_holding", set(dropout.audit["audit_reason"]))
        self.assertIn("buy_replacement", set(dropout.audit["audit_reason"]))

    def test_builds_exposure_audit_with_caveats_and_benchmark_deviation(self):
        positions = pd.DataFrame(
            {
                "trade_date": ["2026-01-05", "2026-01-05"],
                "rqalpha_code": ["A", "B"],
                "weight": [0.6, 0.4],
            }
        )
        exposures = pd.DataFrame(
            {
                "trade_date": ["2026-01-05", "2026-01-05"],
                "rqalpha_code": ["A", "B"],
                "industry": ["bank", "tech"],
                "market_cap": [100.0, 300.0],
                "liquidity": [0.8, 0.4],
                "volatility": [0.2, 0.3],
                "momentum": [0.1, 0.2],
                "value": [0.5, 0.7],
            }
        )
        benchmark = pd.DataFrame(
            {
                "trade_date": ["2026-01-05", "2026-01-05"],
                "rqalpha_code": ["A", "B"],
                "weight": [0.5, 0.5],
            }
        )

        audit = build_exposure_audit(positions, exposures, benchmark_positions=benchmark)

        bank = audit.industry_weights[audit.industry_weights["industry"].eq("bank")].iloc[0]
        self.assertAlmostEqual(float(bank["weight"]), 0.6)
        self.assertAlmostEqual(float(bank["industry_deviation"]), 0.1)
        self.assertIn("missing_input:dividend", audit.caveats)
        self.assertAlmostEqual(float(audit.style_exposures.iloc[0]["market_cap"]), 180.0)

    def test_reconciles_frozen_archive_and_local_q67_baselines_without_mixing_gate_definitions(self):
        current = {
            "gate_definition": "local_q67_high_vol_proxy",
            "execution_engine": "rqalpha",
            "rqalpha_bundle_manifest_sha256": "manifest",
            "annualized_returns": 0.1,
        }
        archive = {
            "gate_definition": "primary_regime=high_vol",
            "execution_engine": "qlib_replay",
            "annualized_returns": 0.2,
        }
        local = {
            "gate_definition": "local_q67_high_vol_proxy",
            "execution_engine": "qlib_replay",
            "annualized_returns": 0.15,
        }

        reconciliation = build_frozen_baseline_reconciliation(current, archive, local)

        self.assertEqual(len(reconciliation), 3)
        archive_row = reconciliation[reconciliation["baseline_kind"].eq("archive_primary_regime")].iloc[0]
        local_row = reconciliation[reconciliation["baseline_kind"].eq("local_replay")].iloc[0]
        self.assertEqual(archive_row["difference_classification"], "门控定义差异")
        self.assertEqual(local_row["difference_classification"], "预期执行引擎差异")

    def test_long_task_protocol_records_precheck_checkpoint_and_progress_log(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            plan = build_performance_precheck_plan(
                task_type="train",
                experiment_id="exp-1",
                sample_start="2026-01-02",
                sample_end="2026-01-05",
                max_instruments=10,
                log_dir=root / "logs",
            )
            checkpoint = write_checkpoint_metadata(
                root / "checkpoint",
                experiment_id="exp-1",
                stage="train",
                completed_steps=["load_data"],
                pending_steps=["fit_model"],
                resume_command="python train.py --resume",
                input_hashes={"config": "abc"},
            )
            record = append_progress_log(
                root / "logs" / "train.log",
                stage="train",
                completed=1,
                total=2,
                output_path=root / "outputs",
                latest_trade_date="2026-01-05",
                target_latest_trade_date="2026-01-05",
                resume_command="python train.py --resume",
            )

            log_lines = (root / "logs" / "train.log").read_text(encoding="utf-8").splitlines()
            checkpoint_exists = Path(checkpoint.checkpoint_path).exists()

        self.assertIn("tail -f", plan.tail_command)
        self.assertTrue(checkpoint_exists)
        self.assertEqual(record["progress_ratio"], 0.5)
        self.assertEqual(json.loads(log_lines[0])["stage"], "train")


if __name__ == "__main__":
    unittest.main()
