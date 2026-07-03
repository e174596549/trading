import tempfile
from pathlib import Path
import unittest

import pandas as pd

from trading_research.bridge.high_vol_gate import (
    HighVolGateError,
    HighVolGateMetadata,
    build_high_vol_gate_state,
    load_high_vol_gate,
    write_high_vol_gate_outputs,
)


class HighVolGateTest(unittest.TestCase):
    def test_loads_gate_and_writes_cash_only_rows_for_non_high_vol_dates(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            gate_path = root / "high_vol_signal.csv"
            gate_path.write_text(
                "date,market_return,decision_vol,high_vol_threshold,high_vol\n"
                "2026-01-02,0.01,0.20,0.18,1\n"
                "2026-01-05,0.00,0.10,0.18,0\n",
                encoding="utf-8",
            )
            gate, metadata = load_high_vol_gate(gate_path)
            state = build_high_vol_gate_state(gate, ["2026-01-02", "2026-01-05"], metadata)
            write_high_vol_gate_outputs(state, metadata, root / "gate_state.csv", root / "gate_metadata.json")
            written = pd.read_csv(root / "gate_state.csv")

        by_date = {row["signal_date"]: row for _, row in written.iterrows()}
        self.assertEqual(by_date["2026-01-02"]["portfolio_state"], "eligible_for_stock_exposure")
        self.assertEqual(by_date["2026-01-05"]["portfolio_state"], "cash_only")
        self.assertFalse(by_date["2026-01-05"]["trade_date_gate_allowed"])
        self.assertFalse(metadata.archive_primary_regime_equivalent)

    def test_rejects_missing_gate_dates(self):
        gate = pd.DataFrame({"signal_date": ["2026-01-02"], "gate_value": [True]})
        metadata = HighVolGateMetadata(source_path="fixture.csv", source_sha256="fixture")

        with self.assertRaisesRegex(HighVolGateError, "high_vol_gate_missing_dates"):
            build_high_vol_gate_state(gate, ["2026-01-02", "2026-01-05"], metadata=metadata)


if __name__ == "__main__":
    unittest.main()
