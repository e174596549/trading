import pickle
import tempfile
from pathlib import Path
import unittest

import h5py
import numpy as np

from trading_research.data_pipeline.rqalpha_bundle import (
    REQUIRED_BUNDLE_FILES,
    build_rqalpha_warehouse_snapshot,
    build_rqalpha_bundle_manifest,
    export_warehouse_to_qlib_provider,
    validate_rqalpha_derived_qlib_provider,
)


class RQAlphaBundleDataSourceTest(unittest.TestCase):
    def test_builds_manifest_from_minimal_bundle(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            bundle = Path(temp_dir) / "bundle"
            _create_minimal_bundle(bundle)

            manifest = build_rqalpha_bundle_manifest(
                bundle,
                benchmark="000300.XSHG",
                generated_at_utc="2026-07-03T00:00:00+00:00",
            )

        self.assertTrue(manifest["required_file_presence_ok"])
        self.assertEqual(set(manifest["required_files"]), set(REQUIRED_BUNDLE_FILES))
        self.assertEqual(manifest["trading_calendar"]["start_date"], "2026-01-02")
        self.assertEqual(manifest["trading_calendar"]["end_date"], "2026-01-05")
        self.assertEqual(manifest["instruments"]["stock_count"], 1)
        self.assertTrue(manifest["benchmark"]["available"])
        self.assertIn("rqalpha_bundle_manifest_sha256", manifest)
        self.assertEqual(manifest["required_files"]["stocks.h5"]["hdf5"]["dataset_count"], 1)

    def test_builds_warehouse_and_exports_rqalpha_derived_qlib_provider(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            bundle = root / "bundle"
            warehouse = root / "warehouse"
            provider = root / "qlib_provider"
            mapping = root / "mapping.yml"
            _create_minimal_bundle(bundle)
            mapping.write_text(
                """
mapping_version: fixture
default_adjustment_policy: fixture_adjustment
default_status_policy: fixture_status
warehouse_tables:
  daily_bar:
    fields:
      open:
        source: stocks.h5.open
        status: direct
        note: ok
      turnover:
        source: missing
        status: missing_blocker
        note: fixture blocker
""",
                encoding="utf-8",
            )

            warehouse_result = build_rqalpha_warehouse_snapshot(
                bundle_dir=bundle,
                output_dir=warehouse,
                field_mapping_path=mapping,
                generated_at_utc="2026-07-03T00:00:00+00:00",
                instrument_types=("CS",),
            )
            export_result = export_warehouse_to_qlib_provider(warehouse, provider)
            smoke = validate_rqalpha_derived_qlib_provider(provider)

        self.assertEqual(warehouse_result.instrument_count, 1)
        self.assertEqual(warehouse_result.trading_date_count, 2)
        self.assertEqual(warehouse_result.daily_bar_rows, 2)
        self.assertEqual(export_result.instrument_count, 1)
        self.assertTrue(smoke.ok)
        self.assertEqual(smoke.reason, "rqalpha_derived_qlib_provider_readable")
        self.assertIn("open", smoke.sample_feature_values)


def _create_minimal_bundle(bundle: Path) -> None:
    bundle.mkdir(parents=True)
    np.save(bundle / "trading_dates.npy", np.array([20260102, 20260105], dtype=np.int64))
    instruments = [
        {
            "order_book_id": "000001.XSHE",
            "type": "CS",
            "status": "Active",
            "exchange": "XSHE",
            "listed_date": "2020-01-01",
            "de_listed_date": "0000-00-00",
        },
        {
            "order_book_id": "000300.XSHG",
            "type": "INDX",
            "status": "Active",
            "exchange": "XSHG",
            "listed_date": "2005-01-01",
            "de_listed_date": "0000-00-00",
        },
    ]
    with (bundle / "instruments.pk").open("wb") as stream:
        pickle.dump(instruments, stream)

    for file_name in REQUIRED_BUNDLE_FILES:
        path = bundle / file_name
        if path.exists():
            continue
        with h5py.File(path, "w") as h5_file:
            if file_name == "stocks.h5":
                dtype = np.dtype(
                    [
                        ("datetime", "<i8"),
                        ("open", "<f8"),
                        ("close", "<f8"),
                        ("high", "<f8"),
                        ("low", "<f8"),
                        ("prev_close", "<f8"),
                        ("limit_up", "<f8"),
                        ("limit_down", "<f8"),
                        ("volume", "<f8"),
                        ("total_turnover", "<f8"),
                    ]
                )
                h5_file.create_dataset(
                    "000001.XSHE",
                    data=np.array(
                        [
                            (20260102, 10.0, 10.5, 10.8, 9.9, 9.8, 11.0, 9.0, 100.0, 1050.0),
                            (20260105, 10.5, 11.0, 11.2, 10.2, 10.5, 11.5, 9.5, 200.0, 2200.0),
                        ],
                        dtype=dtype,
                    ),
                )
            elif file_name in {"suspended_days.h5", "st_stock_days.h5"}:
                h5_file.create_dataset("000001.XSHE", data=np.array([], dtype=np.int64))
            elif file_name == "ex_cum_factor.h5":
                dtype = np.dtype([("start_date", "<i8"), ("ex_cum_factor", "<f8")])
                h5_file.create_dataset("000001.XSHE", data=np.array([(20260102, 1.0)], dtype=dtype))
            elif file_name == "dividends.h5":
                dtype = np.dtype(
                    [
                        ("book_closure_date", "<i8"),
                        ("announcement_date", "<f8"),
                        ("dividend_cash_before_tax", "<f8"),
                        ("ex_dividend_date", "<i8"),
                        ("payable_date", "<i8"),
                        ("round_lot", "<f8"),
                    ]
                )
                h5_file.create_dataset("000001.XSHE", data=np.array([], dtype=dtype))
            elif file_name == "split_factor.h5":
                dtype = np.dtype(
                    [
                        ("ex_date", "<i8"),
                        ("split_factor", "<f8"),
                        ("split_coefficient_to", "<f8"),
                        ("split_coefficient_from", "<f8"),
                    ]
                )
                h5_file.create_dataset("000001.XSHE", data=np.array([], dtype=dtype))
            else:
                h5_file.create_dataset("000001.XSHE", data=np.array([], dtype=np.int64))


if __name__ == "__main__":
    unittest.main()
