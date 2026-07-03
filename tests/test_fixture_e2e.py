import json
import tempfile
from pathlib import Path
import unittest

import pandas as pd
import yaml

from trading_research.analysis.frozen_backtest_report import build_first_validation_report
from trading_research.bridge.frozen_top5 import FrozenTop5Config, build_frozen_top5_hold5_portfolio
from trading_research.qlib_research.score_export import ScoreExportMetadata, write_score_export
from trading_research.rqalpha_strategy.qlib_target_weight import (
    audit_order_request,
    load_target_plan,
    targets_for_state,
)
from trading_research.tools.run_frozen_backtest import export_position_reconciliation


class FixtureEndToEndTest(unittest.TestCase):
    def test_fixture_score_to_portfolio_strategy_plan_and_report(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            score_dir = root / "score"
            portfolio_dir = root / "portfolio"
            backtest_dir = root / "backtest"
            report_dir = root / "report"
            backtest_dir.mkdir()

            score_path = self._write_score_fixture(score_dir)
            coverage_path = self._write_coverage_fixture(root / "coverage.csv")
            gate_path = self._write_gate_fixture(root / "gate.csv")
            calendar_path = root / "calendar.csv"
            pd.DataFrame({"trade_date": ["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]}).to_csv(
                calendar_path,
                index=False,
            )
            daily_status_path = self._write_daily_status_fixture(root / "daily_status.csv")

            build_result = build_frozen_top5_hold5_portfolio(
                score_path=score_path,
                high_vol_gate_state_path=gate_path,
                rqalpha_coverage_report_path=coverage_path,
                calendar_path=calendar_path,
                output_dir=portfolio_dir,
                daily_status_path=daily_status_path,
                config=FrozenTop5Config(portfolio_version="fixture-hold2", topk=2, holding_period=2),
            )
            plan = load_target_plan(build_result.target_weights_path, build_result.portfolio_state_path)
            target, target_state, target_rows = targets_for_state(plan, "2026-01-05")
            no_signal_target, no_signal_state, no_signal_rows = targets_for_state(plan, "2026-01-06")
            cash_target, cash_state, cash_rows = targets_for_state(plan, "2026-01-07")
            blocked_target, blocked_state, blocked_rows = targets_for_state(plan, "2026-01-08")
            cash_request = audit_order_request("2026-01-07", "2026-01-06", cash_target, cash_state, cash_rows)

            states = pd.read_parquet(build_result.portfolio_state_path)
            targets = pd.read_parquet(build_result.target_weights_path)
            self.assertEqual(set(target), {"600000.XSHG", "000001.XSHE"})
            self.assertEqual(target_state["portfolio_state"], "target_ready")
            self.assertFalse(target_rows.empty)
            self.assertEqual(no_signal_target, {})
            self.assertEqual(no_signal_state["portfolio_state"], "no_signal")
            self.assertTrue(no_signal_rows.empty)
            self.assertEqual(cash_request[0]["order_book_id"], "__CASH_ONLY__")
            self.assertEqual(blocked_target, {})
            self.assertEqual(blocked_state["portfolio_state"], "blocked")
            self.assertTrue(blocked_rows.empty)
            self.assertTrue(targets[targets["trade_date"].isin(["2026-01-06", "2026-01-07", "2026-01-08"])].empty)
            self.assertIn("blocked", set(states["portfolio_state"]))

            self._write_backtest_fixture(backtest_dir, states)
            reconciliation_path = export_position_reconciliation(backtest_dir)
            self.assertTrue(Path(reconciliation_path).exists())

            report = build_first_validation_report(
                backtest_dir=backtest_dir,
                target_metadata_path=build_result.metadata_path,
                output_dir=report_dir,
                strategy_name="fixture-hold2",
            )

            self.assertTrue(Path(report.report_path).exists())
            self.assertTrue(Path(report.chart_path).exists())
            self.assertEqual(report.metrics["high_vol_acceptance"]["cash_only_dates"], 1)
            self.assertEqual(report.metrics["high_vol_acceptance"]["no_signal_dates"], 1)
            self.assertGreaterEqual(report.metrics["trade_behavior"]["residual_position_rows"], 1)

    def _write_score_fixture(self, output_dir: Path) -> Path:
        index = pd.MultiIndex.from_tuples(
            [
                ("2026-01-02", "SH600000"),
                ("2026-01-02", "SZ000001"),
                ("2026-01-05", "SH600000"),
                ("2026-01-05", "SZ000001"),
            ],
            names=["datetime", "instrument"],
        )
        prediction = pd.Series([0.9, 0.8, 0.7, 0.6], index=index, name="score")
        metadata = ScoreExportMetadata(
            model_name="alpha_high_vol_v1",
            model_version="gen_003_018_6b83555d",
            train_start="fixture",
            train_end="fixture",
            valid_start="fixture",
            valid_end="fixture",
            label_name="LABEL5",
            feature_set="fixture_features",
            data_version="fixture_rqalpha_derived",
            recorder_id="fixture_recorder",
            source_type="fixture_series",
            source_path=str(output_dir / "source.pkl"),
            source_sha256="fixture_hash",
            strategy_name="fixture-hold2",
            genome="gen_003_018_6b83555d",
            stock_pool="fixture_pool",
        )
        report = write_score_export(
            prediction=prediction,
            output_path=output_dir / "normalized_score.parquet",
            metadata_path=output_dir / "score_metadata.json",
            validation_report_path=output_dir / "score_validation_report.json",
            metadata=metadata,
        )
        return Path(report.output_path)

    def _write_coverage_fixture(self, path: Path) -> Path:
        pd.DataFrame(
            {
                "qlib_code": ["SH600000", "SZ000001"],
                "rqalpha_code": ["600000.XSHG", "000001.XSHE"],
                "in_rqalpha_bundle": [True, True],
                "has_price_data_start": ["2020-01-01", "2020-01-01"],
                "has_price_data_end": ["2026-12-31", "2026-12-31"],
            }
        ).to_csv(path, index=False)
        return path

    def _write_gate_fixture(self, path: Path) -> Path:
        pd.DataFrame(
            {
                "signal_date": ["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"],
                "gate_value": [True, True, False, True],
            }
        ).to_csv(path, index=False)
        return path

    def _write_daily_status_fixture(self, path: Path) -> Path:
        rows = []
        for signal_date in ["2026-01-02", "2026-01-05"]:
            for qlib_code in ["SH600000", "SZ000001"]:
                rows.append(
                    {
                        "signal_date": signal_date,
                        "qlib_code": qlib_code,
                        "is_st": False,
                        "is_suspended": False,
                        "is_tradeable": True,
                        "turnover": 0.02,
                        "listed_days": 200,
                    }
                )
        pd.DataFrame(rows).to_csv(path, index=False)
        return path

    def _write_backtest_fixture(self, backtest_dir: Path, states: pd.DataFrame) -> None:
        trade_dates = states["trade_date"].tolist()
        pd.DataFrame(
            {
                "date": trade_dates,
                "cash": [1000.0, 500.0, 900.0, 900.0],
                "total_value": [1000.0, 1050.0, 1040.0, 1030.0],
                "market_value": [0.0, 550.0, 120.0, 100.0],
                "unit_net_value": [1.0, 1.05, 1.04, 1.03],
                "benchmark_unit_net_value": [1.0, 1.01, 1.0, 0.99],
            }
        ).to_csv(backtest_dir / "portfolio.csv", index=False)
        daily_state = states.copy()
        daily_state["target_count"] = daily_state["selected_count"]
        daily_state.to_csv(backtest_dir / "daily_state.csv", index=False)
        pd.DataFrame(
            {
                "trade_date": ["2026-01-05", "2026-01-07"],
                "signal_date": ["2026-01-02", "2026-01-06"],
                "order_book_id": ["600000.XSHG", "__CASH_ONLY__"],
                "target_weight": [0.5, 0.0],
            }
        ).to_csv(backtest_dir / "order_requests.csv", index=False)
        pd.DataFrame(
            {
                "trade_date": ["2026-01-05", "2026-01-07"],
                "portfolio_state": ["target_ready", "cash_only"],
                "status": ["FILLED", "REJECTED"],
            }
        ).to_csv(backtest_dir / "order_submissions.csv", index=False)
        pd.DataFrame(
            {
                "trading_datetime": ["2026-01-05"],
                "order_book_id": ["600000.XSHG"],
                "side": ["BUY"],
                "last_quantity": [100.0],
                "last_price": [5.0],
                "transaction_cost": [1.0],
            }
        ).to_csv(backtest_dir / "trades.csv", index=False)
        pd.DataFrame(
            {
                "date": ["2026-01-05", "2026-01-07", "2026-01-08"],
                "order_book_id": ["600000.XSHG", "600000.XSHG", "600000.XSHG"],
                "market_value": [550.0, 120.0, 100.0],
            }
        ).to_csv(backtest_dir / "stock_positions.csv", index=False)
        pd.DataFrame(
            {
                "date": trade_dates,
                "trade_count": [0, 1, 0, 0],
                "traded_amount": [0.0, 500.0, 0.0, 0.0],
                "total_value": [1000.0, 1050.0, 1040.0, 1030.0],
                "one_way_turnover": [0.0, 500.0 / 1050.0, 0.0, 0.0],
            }
        ).to_csv(backtest_dir / "turnover.csv", index=False)
        (backtest_dir / "summary.json").write_text(
            json.dumps(
                {
                    "start_date": trade_dates[0],
                    "end_date": trade_dates[-1],
                    "starting_cash": 1000.0,
                    "total_returns": 0.03,
                    "annualized_returns": 0.1,
                    "benchmark_total_returns": -0.01,
                    "benchmark_annualized_returns": -0.03,
                    "alpha": 0.1,
                    "beta": 0.8,
                    "sharpe": 1.2,
                    "max_drawdown": 0.02,
                    "volatility": 0.15,
                    "information_ratio": 0.5,
                    "tracking_error": 0.08,
                    "win_rate": 0.5,
                    "avg_daily_turnover": 0.1,
                    "annualized_twoside_turnover": 2.0,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        (backtest_dir / "metadata.yml").write_text(
            yaml.safe_dump(
                {
                    "strategy_name": "fixture-hold2",
                    "execution_assumption": {
                        "execution_label": "t_plus_1_open_auction_verified",
                        "trigger_phase": "OPEN_AUCTION",
                        "matching_type": "current_bar",
                        "is_t_plus_1": True,
                        "is_fallback": False,
                    },
                    "target_weights_path": "fixture_target_weights.parquet",
                    "target_weights_sha256": "target_hash",
                    "portfolio_state_path": "fixture_portfolio_state.parquet",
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


if __name__ == "__main__":
    unittest.main()
