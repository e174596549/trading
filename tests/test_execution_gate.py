import tempfile
from pathlib import Path
import unittest

from trading_research.rqalpha_strategy.execution_gate import (
    REQUIRED_EXECUTION_ASSUMPTION_FIELDS,
    validate_execution_assumption_fields,
    validate_main_backtest_gate,
)


class ExecutionGateTest(unittest.TestCase):
    def test_missing_execution_spike_blocks_main_backtest(self):
        result = validate_main_backtest_gate(
            execution_spike_passed=False,
            execution_assumption_path="artifacts/execution_spike/execution_assumption.yml",
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "execution_spike_not_passed")

    def test_missing_assumption_file_blocks_main_backtest(self):
        result = validate_main_backtest_gate(
            execution_spike_passed=True,
            execution_assumption_path="/path/not/exist/execution_assumption.yml",
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "execution_assumption_missing")

    def test_existing_assumption_file_allows_gate_after_spike(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            assumption_path = Path(temp_dir) / "execution_assumption.yml"
            assumption_path.write_text("execution_label: daily_current_bar_fallback\n", encoding="utf-8")

            result = validate_main_backtest_gate(
                execution_spike_passed=True,
                execution_assumption_path=assumption_path,
            )

        self.assertTrue(result.ok)

    def test_execution_assumption_schema_requires_machine_readable_fields(self):
        assumption = {field: "value" for field in REQUIRED_EXECUTION_ASSUMPTION_FIELDS}
        assumption.update(
            {
                "execution_label": "daily_current_bar_fallback",
                "is_t_plus_1": False,
                "is_open_execution": False,
                "is_fallback": True,
                "evidence_paths": {},
            }
        )

        result = validate_execution_assumption_fields(assumption)

        self.assertTrue(result.ok)


if __name__ == "__main__":
    unittest.main()
