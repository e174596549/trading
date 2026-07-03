import tempfile
from pathlib import Path
import unittest

import h5py
import numpy as np

from trading_research.data_pipeline.rqalpha_coverage import build_rqalpha_data_coverage_report


def write_bar_dataset(path: Path, code: str, dates: list[int]) -> None:
    dtype = np.dtype([("datetime", "<i8"), ("open", "<f8"), ("close", "<f8")])
    with h5py.File(path, "a") as store:
        data = np.zeros(len(dates), dtype=dtype)
        data["datetime"] = dates
        data["open"] = 1.0
        data["close"] = 1.0
        store.create_dataset(code, data=data)


class RQAlphaCoverageTest(unittest.TestCase):
    def test_builds_coverage_report_for_stocks_and_benchmark(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            stocks_h5 = root / "stocks.h5"
            indexes_h5 = root / "indexes.h5"
            write_bar_dataset(stocks_h5, "600000.XSHG", [20260102000000, 20260105000000])
            write_bar_dataset(indexes_h5, "000300.XSHG", [20260102000000, 20260105000000])

            report, summary = build_rqalpha_data_coverage_report(
                qlib_codes=["SH600000"],
                required_trade_dates=["2026-01-02", "2026-01-05"],
                stocks_h5_path=stocks_h5,
                indexes_h5_path=indexes_h5,
                benchmark_code="SH000300",
            )

        self.assertTrue(summary.is_benchmark_available)
        self.assertEqual(summary.missing_instrument_count, 0)
        self.assertEqual(summary.instruments_with_missing_trade_dates, 0)
        self.assertEqual(report.loc[0, "rqalpha_code"], "600000.XSHG")
        self.assertEqual(report.loc[0, "missing_trade_dates_count"], 0)

    def test_records_missing_stock_dates_and_missing_bundle_key(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            stocks_h5 = root / "stocks.h5"
            indexes_h5 = root / "indexes.h5"
            write_bar_dataset(stocks_h5, "600000.XSHG", [20260102000000])
            write_bar_dataset(indexes_h5, "000300.XSHG", [20260102000000])

            report, summary = build_rqalpha_data_coverage_report(
                qlib_codes=["SH600000", "SZ000001"],
                required_trade_dates=["2026-01-02", "2026-01-05"],
                stocks_h5_path=stocks_h5,
                indexes_h5_path=indexes_h5,
            )

        by_code = {row["qlib_code"]: row for _, row in report.iterrows()}
        self.assertEqual(summary.missing_instrument_count, 1)
        self.assertEqual(summary.instruments_with_missing_trade_dates, 2)
        self.assertEqual(summary.max_missing_trade_dates_count, 2)
        self.assertEqual(by_code["SH600000"]["missing_trade_dates_count"], 1)
        self.assertEqual(by_code["SH600000"]["first_missing_trade_date"], "2026-01-05")
        self.assertFalse(by_code["SZ000001"]["in_rqalpha_bundle"])


if __name__ == "__main__":
    unittest.main()
