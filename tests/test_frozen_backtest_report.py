import json
import tempfile
from pathlib import Path
import unittest
from zipfile import ZipFile

import pandas as pd
import yaml

from trading_research.analysis.frozen_backtest_report import (
    build_first_validation_report,
    build_qlib_rqalpha_reconciliation,
    create_review_archive,
)


class FrozenBacktestReportTest(unittest.TestCase):
    def test_builds_first_validation_report_metrics_and_contribution(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            backtest = root / "backtest"
            target = root / "target"
            report = root / "report"
            backtest.mkdir()
            target.mkdir()

            (backtest / "summary.json").write_text(
                json.dumps(
                    {
                        "start_date": "2026-01-02",
                        "end_date": "2026-01-06",
                        "starting_cash": 1000.0,
                        "total_returns": 0.2,
                        "annualized_returns": 0.3,
                        "benchmark_total_returns": 0.1,
                        "benchmark_annualized_returns": 0.15,
                        "alpha": 0.1,
                        "beta": 0.8,
                        "sharpe": 1.5,
                        "max_drawdown": 0.05,
                        "volatility": 0.2,
                        "information_ratio": 0.7,
                        "tracking_error": 0.1,
                        "win_rate": 0.6,
                        "avg_daily_turnover": 0.03,
                        "annualized_twoside_turnover": 7.5,
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            (backtest / "metadata.yml").write_text(
                yaml.safe_dump(
                    {
                        "strategy_name": "fixture_strategy",
                        "cost_pressure": {
                            "label": "cost_20bp",
                            "slippage_bps": 20,
                            "stock_commission_multiplier": 1.0,
                            "tax_multiplier": 1.0,
                        },
                        "execution_assumption": {
                            "execution_label": "t_plus_1_open_auction_verified",
                            "trigger_phase": "OPEN_AUCTION",
                            "matching_type": "current_bar",
                            "is_t_plus_1": True,
                            "is_fallback": False,
                        },
                        "target_weights_path": "target_weights.parquet",
                        "target_weights_sha256": "target_hash",
                        "portfolio_state_path": "portfolio_state.parquet",
                        "portfolio_state_sha256": "state_hash",
                        "config_snapshot": "config.yml",
                        "config_snapshot_sha256": "config_hash",
                        "result_pickle": "result.pkl",
                        "result_pickle_sha256": "result_hash",
                    },
                    allow_unicode=True,
                    sort_keys=False,
                ),
                encoding="utf-8",
            )
            (target / "target_portfolio_metadata.json").write_text(
                json.dumps(
                    {
                        "metadata": {
                            "score_path": "score.parquet",
                            "score_sha256": "score_hash",
                            "high_vol_gate_state_path": "gate.csv",
                            "high_vol_gate_state_sha256": "gate_hash",
                        }
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            pd.DataFrame(
                {
                    "date": ["2026-01-02", "2026-01-05", "2026-01-06"],
                    "cash": [1000.0, 500.0, 1200.0],
                    "total_value": [1000.0, 1100.0, 1200.0],
                    "market_value": [0.0, 600.0, 0.0],
                    "unit_net_value": [1.0, 1.1, 1.2],
                    "benchmark_unit_net_value": [1.0, 1.02, 1.01],
                }
            ).to_csv(backtest / "portfolio.csv", index=False)
            pd.DataFrame(
                {
                    "signal_date": ["2026-01-01", "2026-01-02", "2026-01-05"],
                    "trade_date": ["2026-01-02", "2026-01-05", "2026-01-06"],
                    "portfolio_state": ["cash_only", "target_ready", "cash_only"],
                    "state_reason": ["gate", "target", "gate"],
                    "gate_value": [False, True, False],
                    "target_count": [0, 1, 0],
                    "target_gross_exposure": [0.0, 1.0, 0.0],
                    "expected_cash_exposure": [1.0, 0.0, 1.0],
                }
            ).to_csv(backtest / "daily_state.csv", index=False)
            pd.DataFrame(
                {
                    "trade_date": ["2026-01-05", "2026-01-06"],
                    "portfolio_state": ["target_ready", "cash_only"],
                    "status": ["FILLED", "FILLED"],
                    "target_weight": [0.6, 0.0],
                }
            ).to_csv(backtest / "order_submissions.csv", index=False)
            pd.DataFrame(
                {
                    "trading_datetime": ["2026-01-05", "2026-01-06"],
                    "order_book_id": ["000001.XSHE", "000001.XSHE"],
                    "side": ["BUY", "SELL"],
                    "last_quantity": [100.0, 100.0],
                    "last_price": [5.0, 6.0],
                    "transaction_cost": [1.0, 1.0],
                }
            ).to_csv(backtest / "trades.csv", index=False)
            pd.DataFrame(
                {
                    "date": ["2026-01-05", "2026-01-06"],
                    "trade_count": [1, 1],
                    "traded_amount": [500.0, 600.0],
                    "total_value": [1100.0, 1200.0],
                    "one_way_turnover": [500.0 / 1100.0, 600.0 / 1200.0],
                }
            ).to_csv(backtest / "turnover.csv", index=False)
            pd.DataFrame(
                {
                    "trade_date": ["2026-01-06"],
                    "order_book_id": ["000001.XSHE"],
                    "is_residual_position": [True],
                    "days_since_target_zero": [1],
                }
            ).to_csv(backtest / "position_reconciliation.csv", index=False)
            pd.DataFrame(
                {
                    "date": ["2026-01-05"],
                    "order_book_id": ["000001.XSHE"],
                    "market_value": [600.0],
                }
            ).to_csv(backtest / "stock_positions.csv", index=False)
            qlib_daily_returns_path = root / "qlib_daily_returns.csv"
            pd.DataFrame(
                {
                    "date": ["2026-01-02", "2026-01-05", "2026-01-06"],
                    "qlib_return": [0.0, 0.1, 0.2],
                }
            ).to_csv(qlib_daily_returns_path, index=False)

            result = build_first_validation_report(
                backtest_dir=backtest,
                target_metadata_path=target / "target_portfolio_metadata.json",
                output_dir=report,
                strategy_name="fixture_strategy",
                qlib_daily_returns_path=qlib_daily_returns_path,
                reconciliation_diff_threshold=0.01,
            )

            metrics = result.metrics
            self.assertTrue(Path(result.report_path).exists())
            self.assertTrue(Path(result.daily_returns_path).exists())
            self.assertTrue(Path(result.daily_returns_parquet_path).exists())
            self.assertTrue(Path(result.stock_contribution_path).exists())
            self.assertTrue(Path(result.stock_contribution_parquet_path).exists())
            self.assertTrue(Path(result.chart_path).exists())
            self.assertTrue(Path(result.report_metadata_path).exists())
            self.assertTrue(Path(result.qlib_rqalpha_reconciliation_path).exists())
            self.assertEqual(metrics["high_vol_acceptance"]["high_vol_signal_dates"], 1)
            self.assertEqual(metrics["high_vol_acceptance"]["actual_holding_days"], 1)
            self.assertAlmostEqual(metrics["performance"]["calmar"], 6.0)
            self.assertEqual(metrics["contribution"]["top1_order_book_id"], "000001.XSHE")
            self.assertGreater(metrics["contribution"]["top1_return_contribution"], 0.0)
            self.assertEqual(metrics["cost_pressure"]["label"], "cost_20bp")
            self.assertAlmostEqual(metrics["cost_pressure"]["transaction_cost_drag"], 0.002)
            self.assertEqual(metrics["trade_behavior"]["trade_count"], 2)
            self.assertEqual(metrics["trade_behavior"]["buy_count"], 1)
            self.assertEqual(metrics["trade_behavior"]["sell_count"], 1)
            self.assertEqual(metrics["trade_behavior"]["residual_position_rows"], 1)
            self.assertGreater(metrics["trade_behavior"]["avg_one_way_turnover"], 0.0)
            self.assertAlmostEqual(metrics["trade_behavior"]["avg_holding_days"], 1.0)
            self.assertAlmostEqual(metrics["trade_behavior"]["max_single_position_weight"], 600.0 / 1100.0)
            self.assertTrue(metrics["qlib_rqalpha_reconciliation"]["available"])
            self.assertEqual(metrics["qlib_rqalpha_reconciliation"]["diff_flag_count"], 1)

    def test_builds_qlib_rqalpha_reconciliation_with_diagnosis_hint(self):
        result = build_qlib_rqalpha_reconciliation(
            qlib_daily_returns=pd.DataFrame({"date": ["2026-01-05", "2026-01-06"], "daily_return": [0.01, 0.0]}),
            rqalpha_daily_returns=pd.DataFrame(
                {"date": ["2026-01-05", "2026-01-06"], "rqalpha_return": [0.011, -0.03]}
            ),
            qlib_turnover=pd.DataFrame({"date": ["2026-01-06"], "one_way_turnover": [0.2]}),
            rqalpha_turnover=pd.DataFrame({"date": ["2026-01-06"], "one_way_turnover": [0.5]}),
            diff_threshold=0.01,
        )

        flagged = result[result["date"] == "2026-01-06"].iloc[0]
        self.assertTrue(bool(flagged["diff_flag"]))
        self.assertIn("撮合类型", flagged["diagnosis_hint"])
        self.assertAlmostEqual(float(flagged["qlib_turnover"]), 0.2)
        self.assertAlmostEqual(float(flagged["rqalpha_turnover"]), 0.5)

    def test_create_review_archive_skips_large_binary_and_archive_itself(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            source.mkdir()
            (source / "report.md").write_text("# 报告\n", encoding="utf-8")
            (source / "data.h5").write_bytes(b"binary")
            archive_path = source / "review.zip"

            result = create_review_archive(
                output_path=archive_path,
                include_paths=[source],
                root_dir=root,
            )

            with ZipFile(result.archive_path) as archive:
                names = set(archive.namelist())

        self.assertIn("source/report.md", names)
        self.assertNotIn("source/data.h5", names)
        self.assertNotIn("source/review.zip", names)


if __name__ == "__main__":
    unittest.main()
