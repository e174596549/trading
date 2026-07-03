from datetime import date
from pathlib import Path
import unittest

from trading_research.bridge.alignment import signal_date_to_trade_date
from trading_research.bridge.mapping import map_qlib_code_to_rqalpha
from trading_research.data_pipeline.calendar import TradingCalendar, TradingCalendarError
from trading_research.data_pipeline.instruments import (
    InstrumentMapper,
    InstrumentMappingError,
    normalize_qlib_code,
    qlib_to_rqalpha_code,
    validate_dim_instrument,
)
from trading_research.data_pipeline.warehouse_validation import validate_warehouse_inputs, validate_warehouse_tables


DIM_INSTRUMENT_ROWS = [
    {
        "instrument_id": "600000",
        "qlib_code": "SH600000",
        "rqalpha_code": "600000.XSHG",
        "exchange": "SH",
        "list_date": "1999-11-10",
        "is_active": True,
    },
    {
        "instrument_id": "000001",
        "qlib_code": "SZ000001",
        "rqalpha_code": "000001.XSHE",
        "exchange": "SZ",
        "list_date": "1991-04-03",
        "is_active": True,
    },
]


class WarehouseFoundationTest(unittest.TestCase):
    def test_normalizes_common_qlib_code_forms(self):
        self.assertEqual(normalize_qlib_code("SH600000"), "SH600000")
        self.assertEqual(normalize_qlib_code("600000.SH"), "SH600000")
        self.assertEqual(normalize_qlib_code("SZ000001"), "SZ000001")
        self.assertEqual(normalize_qlib_code("000001.SZ"), "SZ000001")

    def test_maps_qlib_code_to_rqalpha_code(self):
        self.assertEqual(qlib_to_rqalpha_code("SH600000"), "600000.XSHG")
        self.assertEqual(qlib_to_rqalpha_code("000001.SZ"), "000001.XSHE")

    def test_validates_dim_instrument_required_fields_and_uniqueness(self):
        rows = DIM_INSTRUMENT_ROWS + [
            {
                "instrument_id": "600000",
                "qlib_code": "SH600000",
                "rqalpha_code": "600000.XSHG",
                "exchange": "SH",
                "list_date": "1999-11-10",
                "is_active": True,
            },
            {
                "instrument_id": "missing_fields",
                "qlib_code": "",
                "rqalpha_code": "",
                "exchange": "SH",
                "list_date": "2020-01-01",
                "is_active": True,
            },
        ]

        issues = validate_dim_instrument(rows)
        reasons = {(issue.field, issue.reason) for issue in issues}

        self.assertIn(("instrument_id", "duplicate_active_value"), reasons)
        self.assertIn(("qlib_code", "duplicate_active_value"), reasons)
        self.assertIn(("rqalpha_code", "duplicate_active_value"), reasons)
        self.assertIn(("qlib_code", "missing_required_field"), reasons)

    def test_mapper_requires_dim_instrument_membership(self):
        mapper = InstrumentMapper.from_dim_instrument(DIM_INSTRUMENT_ROWS)

        self.assertEqual(map_qlib_code_to_rqalpha("600000.SH", mapper), "600000.XSHG")
        self.assertEqual(map_qlib_code_to_rqalpha("000001.XSHE", mapper), "000001.XSHE")
        with self.assertRaises(InstrumentMappingError):
            map_qlib_code_to_rqalpha("SH999999", mapper)

    def test_calendar_aligns_signal_date_to_next_trade_date(self):
        calendar = TradingCalendar.from_dates(["2026-01-02", "2026-01-05", "2026-01-06"])

        signal_date, trade_date = signal_date_to_trade_date(calendar, "2026-01-02")

        self.assertEqual(signal_date, date(2026, 1, 2))
        self.assertEqual(trade_date, date(2026, 1, 5))
        self.assertEqual(calendar.prev_trade_date("2026-01-05"), date(2026, 1, 2))

    def test_calendar_rejects_invalid_or_unresolvable_signal_dates(self):
        calendar = TradingCalendar.from_dates(["2026-01-02", "2026-01-05"])

        with self.assertRaises(TradingCalendarError):
            calendar.next_trade_date("2026-01-03")
        with self.assertRaises(TradingCalendarError):
            calendar.next_trade_date("2026-01-05")

    def test_mvp_validation_only_blocks_minimum_inputs(self):
        result = validate_warehouse_inputs(
            mode="mvp_frozen_signal",
            available_inputs={
                "dim_instrument": True,
                "trading_calendar": True,
                "daily_status": True,
                "frozen_score": True,
                "high_vol_gate": True,
                "rqalpha_data_coverage": True,
                "daily_bar": False,
            },
        )

        self.assertTrue(result.ok)
        self.assertIn("full_research_input_missing:daily_bar", result.warnings)

    def test_mvp_validation_blocks_missing_frozen_inputs(self):
        result = validate_warehouse_inputs(
            mode="mvp_frozen_signal",
            available_inputs={
                "dim_instrument": True,
                "trading_calendar": True,
                "daily_status": True,
                "frozen_score": True,
                "rqalpha_data_coverage": True,
            },
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.blocking_missing, ("high_vol_gate",))

    def test_full_research_validation_blocks_full_tables(self):
        result = validate_warehouse_inputs(
            mode="full_research",
            available_inputs={
                "dim_instrument": True,
                "trading_calendar": True,
                "daily_status": True,
                "frozen_score": True,
                "high_vol_gate": True,
                "rqalpha_data_coverage": True,
            },
        )

        self.assertFalse(result.ok)
        self.assertIn("daily_bar", result.blocking_missing)
        self.assertIn("fundamentals_pit", result.blocking_missing)

    def test_full_research_table_validation_accepts_fixture_schema(self):
        fixture_root = Path(__file__).parent / "fixtures" / "warehouse"

        result = validate_warehouse_tables(fixture_root, mode="full_research")

        self.assertTrue(result.ok, result.issues)

    def test_table_validation_reports_required_columns_and_duplicate_keys(self):
        fixture_root = Path(__file__).parent / "fixtures" / "warehouse"
        with self.subTest("missing table"):
            result = validate_warehouse_tables(fixture_root / "missing", mode="full_research")
            reasons = {(issue.table, issue.reason) for issue in result.issues}
            self.assertIn(("dim_instrument", "missing_blocking_table"), reasons)

        with self.subTest("duplicate calendar"):
            import tempfile
            import shutil

            with tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                for source in fixture_root.glob("*.csv"):
                    shutil.copy(source, root / source.name)
                (root / "trading_calendar.csv").write_text(
                    "trade_date\n2026-01-02\n2026-01-02\n",
                    encoding="utf-8",
                )
                result = validate_warehouse_tables(root, mode="full_research")
                reasons = {(issue.table, issue.reason, issue.field) for issue in result.issues}
                self.assertIn(("trading_calendar", "duplicate_trade_date", "trade_date"), reasons)


if __name__ == "__main__":
    unittest.main()
