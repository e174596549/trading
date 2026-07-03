import tempfile
from pathlib import Path
import unittest

import pandas as pd

from trading_research.bridge.target_portfolio import (
    raise_if_invalid,
    validate_target_portfolio,
    write_target_portfolio_outputs,
)
from trading_research.data_pipeline.calendar import TradingCalendar


def target_rows() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "signal_date": "2026-01-02",
                "trade_date": "2026-01-05",
                "rqalpha_code": "600000.XSHG",
                "target_weight": 0.5,
                "desired_target_weight": 0.5,
                "executable_target_weight": 0.5,
                "portfolio_version": "hold5",
                "action_type": "rebalance",
                "reason": "topk_selected",
                "is_tradeable": True,
                "is_st": False,
                "is_suspended": False,
            },
            {
                "signal_date": "2026-01-02",
                "trade_date": "2026-01-05",
                "rqalpha_code": "000001.XSHE",
                "target_weight": 0.5,
                "desired_target_weight": 0.5,
                "executable_target_weight": 0.5,
                "portfolio_version": "hold5",
                "action_type": "rebalance",
                "reason": "topk_selected",
                "is_tradeable": True,
                "is_st": False,
                "is_suspended": False,
            },
        ]
    )


def state_rows(portfolio_state: str = "target_ready") -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "signal_date": "2026-01-02",
                "trade_date": "2026-01-05",
                "portfolio_version": "hold5",
                "portfolio_state": portfolio_state,
                "target_gross_exposure": 1.0 if portfolio_state == "target_ready" else 0.0,
                "expected_cash_exposure": 0.0 if portfolio_state == "target_ready" else 1.0,
                "selected_count": 2,
                "executable_count": 2,
                "blocked_count": 0,
                "state_reason": "fixture",
                "gate_source": "fixture_gate",
                "gate_value": True,
            }
        ]
    )


class TargetPortfolioTest(unittest.TestCase):
    def test_validates_and_writes_split_target_portfolio_outputs(self):
        calendar = TradingCalendar.from_dates(["2026-01-02", "2026-01-05"])
        targets = target_rows()
        states = state_rows()

        issues = validate_target_portfolio(targets, states, calendar)

        self.assertEqual(issues, [])
        with tempfile.TemporaryDirectory() as temp_dir:
            result = write_target_portfolio_outputs(targets, states, temp_dir, portfolio_version="hold5")
            self.assertTrue(Path(result.target_weights_path).exists())
            self.assertTrue(Path(result.portfolio_state_path).exists())
            self.assertTrue(Path(result.metadata_path).exists())

    def test_detects_weight_date_and_tradeability_violations(self):
        calendar = TradingCalendar.from_dates(["2026-01-02", "2026-01-05"])
        targets = target_rows()
        targets.loc[0, "target_weight"] = -0.1
        targets.loc[0, "trade_date"] = "2026-01-02"
        targets.loc[1, "is_st"] = True

        issues = validate_target_portfolio(targets, state_rows(), calendar)
        reasons = {(issue.field, issue.reason) for issue in issues}

        self.assertIn(("target_weight", "negative_weight"), reasons)
        self.assertIn(("trade_date", "trade_date_not_next_trading_date"), reasons)
        self.assertIn(("is_st", "st_security_not_allowed"), reasons)

    def test_cash_only_and_no_signal_have_distinct_state_semantics(self):
        calendar = TradingCalendar.from_dates(["2026-01-02", "2026-01-05"])
        cash_only = state_rows(portfolio_state="cash_only")
        no_signal = state_rows(portfolio_state="no_signal")

        self.assertEqual(validate_target_portfolio(pd.DataFrame(columns=target_rows().columns), cash_only, calendar), [])
        no_signal_issues = validate_target_portfolio(target_rows(), no_signal, calendar)
        self.assertIn(("portfolio_state", "no_signal_must_not_have_rows"), {(i.field, i.reason) for i in no_signal_issues})

    def test_raise_if_invalid_summarizes_issues(self):
        calendar = TradingCalendar.from_dates(["2026-01-02", "2026-01-05"])
        targets = target_rows().drop(columns=["action_type"])
        issues = validate_target_portfolio(targets, state_rows(), calendar)

        with self.assertRaisesRegex(Exception, "target_portfolio_invalid"):
            raise_if_invalid(issues)


if __name__ == "__main__":
    unittest.main()
