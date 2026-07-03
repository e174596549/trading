import tempfile
from pathlib import Path
import unittest

import pandas as pd

from trading_research.rqalpha_strategy.qlib_target_weight import (
    audit_order_request,
    audit_order_result,
    load_target_plan,
    targets_for_state,
)


class QlibTargetWeightStrategyTest(unittest.TestCase):
    def test_loads_plan_and_resolves_target_ready_date(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            targets = pd.DataFrame(
                [
                    {
                        "signal_date": "2026-01-02",
                        "trade_date": "2026-01-05",
                        "rqalpha_code": "600000.XSHG",
                        "executable_target_weight": 0.5,
                        "is_tradeable": True,
                        "is_st": False,
                        "is_suspended": False,
                    }
                ]
            )
            states = pd.DataFrame(
                [
                    {
                        "signal_date": "2026-01-02",
                        "trade_date": "2026-01-05",
                        "portfolio_state": "target_ready",
                        "state_reason": "fixture",
                    },
                    {
                        "signal_date": "2026-01-05",
                        "trade_date": "2026-01-06",
                        "portfolio_state": "cash_only",
                        "state_reason": "non_high_vol",
                    },
                ]
            )
            target_path = root / "targets.parquet"
            state_path = root / "states.parquet"
            targets.to_parquet(target_path, index=False)
            states.to_parquet(state_path, index=False)

            plan = load_target_plan(target_path, state_path)
            target, state, rows = targets_for_state(plan, "2026-01-05")
            cash_target, cash_state, cash_rows = targets_for_state(plan, "2026-01-06")

        self.assertEqual(plan.universe, ("600000.XSHG",))
        self.assertEqual(target, {"600000.XSHG": 0.5})
        self.assertEqual(state["portfolio_state"], "target_ready")
        self.assertFalse(rows.empty)
        self.assertEqual(cash_target, {})
        self.assertEqual(cash_state["portfolio_state"], "cash_only")
        self.assertTrue(cash_rows.empty)

    def test_audit_order_result_preserves_reject_reason(self):
        rows = pd.DataFrame(
            [
                {
                    "rqalpha_code": "600000.XSHG",
                    "desired_target_weight": 0.5,
                    "executable_target_weight": 0.5,
                }
            ]
        )

        audit = audit_order_result(
            trade_date="2026-01-05",
            signal_date="2026-01-02",
            target_portfolio={"600000.XSHG": 0.5},
            result={"600000.XSHG": "limit_up_buy"},
            state={"portfolio_state": "target_ready", "state_reason": "fixture"},
            rows=rows,
        )

        self.assertEqual(audit[0]["result_type"], "reject_reason")
        self.assertEqual(audit[0]["reject_reason"], "limit_up_buy")

    def test_audit_order_request_records_target_and_cash_only_intent(self):
        rows = pd.DataFrame(
            [
                {
                    "rqalpha_code": "600000.XSHG",
                    "desired_target_weight": 0.5,
                    "executable_target_weight": 0.4,
                    "reason": "topk_selected",
                }
            ]
        )

        target_ready = audit_order_request(
            trade_date="2026-01-05",
            signal_date="2026-01-02",
            target_portfolio={"600000.XSHG": 0.4},
            state={"portfolio_state": "target_ready", "state_reason": "fixture"},
            rows=rows,
        )
        cash_only = audit_order_request(
            trade_date="2026-01-06",
            signal_date="2026-01-05",
            target_portfolio={},
            state={"portfolio_state": "cash_only", "state_reason": "non_high_vol"},
            rows=pd.DataFrame(),
        )

        self.assertEqual(target_ready[0]["order_book_id"], "600000.XSHG")
        self.assertEqual(target_ready[0]["target_weight"], 0.4)
        self.assertEqual(target_ready[0]["request_reason"], "topk_selected")
        self.assertEqual(cash_only[0]["order_book_id"], "__CASH_ONLY__")
        self.assertEqual(cash_only[0]["request_reason"], "explicit_zero_stock_exposure")


if __name__ == "__main__":
    unittest.main()
