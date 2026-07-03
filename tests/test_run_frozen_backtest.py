import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

import pandas as pd

from trading_research.tools.run_frozen_backtest import (
    build_rqalpha_config,
    export_position_reconciliation,
    export_rqalpha_result,
)


class RunFrozenBacktestExportTest(unittest.TestCase):
    def test_build_rqalpha_config_covers_execution_cost_analyser_and_logging(self):
        config = build_rqalpha_config(
            plan=SimpleNamespace(start_date="2026-01-05", end_date="2026-01-07"),
            assumption={"frequency": "1d", "matching_type": "current_bar"},
            args=SimpleNamespace(
                initial_cash=12345.0,
                bundle_dir="/tmp/rqalpha_bundle",
                log_level="info",
                slippage_bps=20.0,
                stock_commission_multiplier=1.5,
                tax_multiplier=2.0,
                benchmark="000300.XSHG",
            ),
        )

        self.assertEqual(config["base"]["accounts"], {"stock": 12345.0})
        self.assertEqual(config["base"]["data_bundle_path"], "/tmp/rqalpha_bundle")
        self.assertEqual(config["extra"]["log_level"], "info")
        self.assertEqual(config["mod"]["sys_simulation"]["matching_type"], "current_bar")
        self.assertAlmostEqual(config["mod"]["sys_simulation"]["slippage"], 0.002)
        self.assertEqual(config["mod"]["sys_transaction_cost"]["stock_commission_multiplier"], 1.5)
        self.assertEqual(config["mod"]["sys_transaction_cost"]["tax_multiplier"], 2.0)
        self.assertEqual(config["mod"]["sys_analyser"]["benchmark"], "000300.XSHG")

    def test_export_position_reconciliation_marks_residual_cash_only_positions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            pd.DataFrame(
                {
                    "trade_date": ["2026-01-05", "2026-01-06", "2026-01-07"],
                    "signal_date": ["2026-01-02", "2026-01-05", "2026-01-06"],
                    "portfolio_state": ["target_ready", "cash_only", "cash_only"],
                    "state_reason": ["target", "non_high_vol", "non_high_vol"],
                }
            ).to_csv(output_dir / "daily_state.csv", index=False)
            pd.DataFrame(
                {
                    "trade_date": ["2026-01-05", "2026-01-06", "2026-01-07"],
                    "signal_date": ["2026-01-02", "2026-01-05", "2026-01-06"],
                    "order_book_id": ["600000.XSHG", "__CASH_ONLY__", "__CASH_ONLY__"],
                    "target_weight": [0.4, 0.0, 0.0],
                }
            ).to_csv(output_dir / "order_requests.csv", index=False)
            pd.DataFrame(
                {
                    "date": ["2026-01-05", "2026-01-06", "2026-01-07"],
                    "total_value": [1000.0, 1000.0, 1000.0],
                }
            ).to_csv(output_dir / "portfolio.csv", index=False)
            pd.DataFrame(
                {
                    "date": ["2026-01-05", "2026-01-06", "2026-01-07"],
                    "order_book_id": ["600000.XSHG", "600000.XSHG", "600000.XSHG"],
                    "market_value": [400.0, 500.0, 300.0],
                }
            ).to_csv(output_dir / "stock_positions.csv", index=False)

            path = export_position_reconciliation(output_dir)
            result = pd.read_csv(path)

            residual = result[result["portfolio_state"] == "cash_only"].sort_values("trade_date")
            self.assertEqual(str(path), str(output_dir / "position_reconciliation.csv"))
            self.assertTrue((output_dir / "position_reconciliation.parquet").exists())
            self.assertEqual(residual["is_residual_position"].astype(str).str.lower().tolist(), ["true", "true"])
            self.assertEqual(residual["days_since_target_zero"].tolist(), [1, 2])
            self.assertEqual(residual["retry_sell_flag"].astype(str).str.lower().tolist(), ["true", "true"])
            self.assertAlmostEqual(float(residual.iloc[0]["actual_position_weight"]), 0.5)

    def test_export_rqalpha_result_writes_csv_and_parquet_outputs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            result = {
                "sys_analyser": {
                    "trades": pd.DataFrame(
                        {
                            "trading_datetime": ["2026-01-05"],
                            "order_book_id": ["600000.XSHG"],
                            "side": ["BUY"],
                            "last_quantity": [100.0],
                            "last_price": [5.0],
                        }
                    ),
                    "portfolio": pd.DataFrame(
                        {
                            "date": ["2026-01-05"],
                            "total_value": [1000.0],
                        }
                    ),
                }
            }
            exported = export_rqalpha_result(
                result=result,
                audit_store={
                    "order_requests": [
                        {
                            "trade_date": "2026-01-05",
                            "order_book_id": "600000.XSHG",
                            "target_weight": 0.5,
                        }
                    ],
                    "order_submissions": [
                        {
                            "trade_date": "2026-01-05",
                            "order_book_id": "600000.XSHG",
                            "result_type": "Order",
                        }
                    ],
                },
                output_dir=output_dir,
            )

            self.assertTrue(Path(exported["trades"]).exists())
            self.assertTrue(Path(exported["trades_parquet"]).exists())
            self.assertTrue(Path(exported["order_requests"]).exists())
            self.assertTrue(Path(exported["order_requests_parquet"]).exists())
            self.assertTrue(Path(exported["turnover"]).exists())


if __name__ == "__main__":
    unittest.main()
