import tempfile
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from trading_research.bridge.frozen_top5 import (
    FrozenTop5Config,
    build_frozen_top5_hold5_portfolio,
    clean_scores_for_mvp,
)
from trading_research.data_pipeline.calendar import TradingCalendar
from trading_research.tools.build_frozen_top5_portfolio import main as build_frozen_top5_main


class FrozenTop5Test(unittest.TestCase):
    def test_builds_hold5_targets_with_gate_priority(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            score_rows = []
            signal_dates = ["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09"]
            for date_index, signal_date in enumerate(signal_dates):
                for code_index in range(6):
                    qlib_code = f"SH60000{code_index}"
                    score_rows.append(
                        {
                            "signal_date": signal_date,
                            "qlib_code": qlib_code,
                            "score": float(100 - code_index + date_index),
                            "model_version": "fixture_model",
                        }
                    )
            score_path = root / "score.parquet"
            pd.DataFrame(score_rows).to_parquet(score_path, index=False)

            gate_path = root / "gate.csv"
            pd.DataFrame(
                {
                    "signal_date": signal_dates,
                    "gate_value": [True, True, False, True, True, True],
                }
            ).to_csv(gate_path, index=False)

            coverage_path = root / "coverage.csv"
            pd.DataFrame(
                {
                    "qlib_code": [f"SH60000{idx}" for idx in range(6)],
                    "rqalpha_code": [f"60000{idx}.XSHG" for idx in range(6)],
                    "in_rqalpha_bundle": [True] * 6,
                    "has_price_data_start": ["2020-01-01"] * 6,
                    "has_price_data_end": ["2026-12-31"] * 6,
                }
            ).to_csv(coverage_path, index=False)

            calendar_path = root / "day.txt"
            calendar_path.write_text("\n".join(signal_dates + ["2026-01-12"]) + "\n", encoding="utf-8")

            result = build_frozen_top5_hold5_portfolio(
                score_path=score_path,
                high_vol_gate_state_path=gate_path,
                rqalpha_coverage_report_path=coverage_path,
                calendar_path=calendar_path,
                output_dir=root / "portfolio",
                config=FrozenTop5Config(topk=5, holding_period=5),
            )
            targets = pd.read_parquet(result.target_weights_path)
            states = pd.read_parquet(result.portfolio_state_path)

        self.assertEqual(result.rebalance_count, 2)
        self.assertEqual(result.cash_only_count, 1)
        self.assertEqual(result.target_weight_rows, 10)
        self.assertEqual(set(targets.groupby("signal_date")["target_weight"].sum().round(8)), {1.0})
        self.assertIn("non_high_vol_signal_date_gate_priority", set(states["state_reason"]))
        self.assertIn("hold_interval_not_elapsed", set(states["state_reason"]))

    def test_cli_builds_hold10_comparison_version(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            signal_dates = [
                "2026-01-02",
                "2026-01-05",
                "2026-01-06",
                "2026-01-07",
                "2026-01-08",
                "2026-01-09",
                "2026-01-12",
                "2026-01-13",
                "2026-01-14",
                "2026-01-15",
                "2026-01-16",
                "2026-01-19",
            ]
            score_rows = []
            for date_index, signal_date in enumerate(signal_dates):
                for code_index in range(3):
                    score_rows.append(
                        {
                            "signal_date": signal_date,
                            "qlib_code": f"SH60000{code_index}",
                            "score": float(100 - code_index + date_index),
                            "model_version": "fixture_model",
                        }
                    )
            score_path = root / "score.parquet"
            pd.DataFrame(score_rows).to_parquet(score_path, index=False)

            gate_path = root / "gate.csv"
            pd.DataFrame({"signal_date": signal_dates, "gate_value": [True] * len(signal_dates)}).to_csv(
                gate_path,
                index=False,
            )

            coverage_path = root / "coverage.csv"
            pd.DataFrame(
                {
                    "qlib_code": [f"SH60000{idx}" for idx in range(3)],
                    "rqalpha_code": [f"60000{idx}.XSHG" for idx in range(3)],
                    "in_rqalpha_bundle": [True] * 3,
                    "has_price_data_start": ["2020-01-01"] * 3,
                    "has_price_data_end": ["2026-12-31"] * 3,
                }
            ).to_csv(coverage_path, index=False)

            calendar_path = root / "trading_dates.npy"
            np.save(calendar_path, np.array([int(date.replace("-", "")) for date in signal_dates + ["2026-01-20"]]))
            output_dir = root / "portfolio"

            exit_code = build_frozen_top5_main(
                [
                    "--score-path",
                    str(score_path),
                    "--gate-state-path",
                    str(gate_path),
                    "--coverage-report-path",
                    str(coverage_path),
                    "--calendar-path",
                    str(calendar_path),
                    "--output-dir",
                    str(output_dir),
                    "--topk",
                    "2",
                    "--holding-period",
                    "10",
                    "--portfolio-version",
                    "hold10-fixture",
                ]
            )
            targets = pd.read_parquet(output_dir / "target_weights.parquet")
            states = pd.read_parquet(output_dir / "portfolio_state.parquet")
            metadata = (output_dir / "target_portfolio_metadata.json").read_text(encoding="utf-8")

        self.assertEqual(exit_code, 0)
        self.assertEqual(len(targets), 4)
        self.assertEqual(int((states["portfolio_state"] == "target_ready").sum()), 2)
        self.assertIn("hold10-fixture", metadata)

    def test_clean_scores_filters_a_share_status_and_invalid_boundaries(self):
        calendar = TradingCalendar.from_dates(["2026-01-02", "2026-01-05"])
        score = pd.DataFrame(
            [
                {"signal_date": "2026-01-02", "qlib_code": "SH600000", "score": 1.0, "model_version": "m"},
                {"signal_date": "2026-01-02", "qlib_code": "SH600001", "score": 0.9, "model_version": "m"},
                {"signal_date": "2026-01-02", "qlib_code": "SH600002", "score": 0.8, "model_version": "m"},
                {"signal_date": "2026-01-02", "qlib_code": "SH600003", "score": 0.7, "model_version": "m"},
                {"signal_date": "2026-01-02", "qlib_code": "SH600004", "score": 0.6, "model_version": "m"},
                {"signal_date": "2026-01-02", "qlib_code": "SH600005", "score": 0.5, "model_version": "m"},
                {"signal_date": "2026-01-02", "qlib_code": "XX000001", "score": 0.4, "model_version": "m"},
                {"signal_date": "2026-01-03", "qlib_code": "SH600000", "score": 0.3, "model_version": "m"},
                {"signal_date": "2026-01-02", "qlib_code": "SH600006", "score": float("nan"), "model_version": "m"},
            ]
        )
        coverage = pd.DataFrame(
            {
                "qlib_code": [f"SH60000{idx}" for idx in range(7)],
                "rqalpha_code": [f"60000{idx}.XSHG" for idx in range(7)],
                "in_rqalpha_bundle": [True] * 7,
                "has_price_data_start": ["2020-01-01"] * 7,
                "has_price_data_end": ["2026-12-31"] * 7,
            }
        )
        daily_status = pd.DataFrame(
            [
                {
                    "signal_date": "2026-01-02",
                    "qlib_code": "SH600000",
                    "is_st": False,
                    "is_suspended": False,
                    "is_tradeable": True,
                    "turnover": 0.02,
                    "listed_days": 200,
                },
                {
                    "signal_date": "2026-01-02",
                    "qlib_code": "SH600001",
                    "is_st": True,
                    "is_suspended": False,
                    "is_tradeable": True,
                    "turnover": 0.02,
                    "listed_days": 200,
                },
                {
                    "signal_date": "2026-01-02",
                    "qlib_code": "SH600002",
                    "is_st": False,
                    "is_suspended": True,
                    "is_tradeable": True,
                    "turnover": 0.02,
                    "listed_days": 200,
                },
                {
                    "signal_date": "2026-01-02",
                    "qlib_code": "SH600003",
                    "is_st": False,
                    "is_suspended": False,
                    "is_tradeable": True,
                    "turnover": 0.0001,
                    "listed_days": 200,
                },
                {
                    "signal_date": "2026-01-02",
                    "qlib_code": "SH600004",
                    "is_st": False,
                    "is_suspended": False,
                    "is_tradeable": True,
                    "turnover": 0.02,
                    "listed_days": 10,
                },
                {
                    "signal_date": "2026-01-02",
                    "qlib_code": "SH600006",
                    "is_st": False,
                    "is_suspended": False,
                    "is_tradeable": True,
                    "turnover": 0.02,
                    "listed_days": 200,
                },
            ]
        )

        clean, audit = clean_scores_for_mvp(
            score,
            coverage,
            calendar,
            FrozenTop5Config(min_listed_days=60, min_turnover=0.001),
            daily_status=daily_status,
        )

        reasons = set(audit["filter_reason"])
        self.assertEqual(clean["qlib_code"].tolist(), ["SH600000"])
        self.assertIn("is_st", reasons)
        self.assertIn("is_suspended", reasons)
        self.assertIn("low_turnover", reasons)
        self.assertIn("listed_days_below_min", reasons)
        self.assertIn("missing_daily_status", reasons)
        self.assertIn("invalid_signal_date|missing_daily_status", reasons)
        self.assertIn("invalid_score", reasons)
        self.assertIn("unmapped_code|not_in_rqalpha_bundle|missing_daily_status", reasons)


if __name__ == "__main__":
    unittest.main()
