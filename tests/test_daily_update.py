import json
import pickle
import tempfile
from pathlib import Path
import unittest

import h5py
import numpy as np

from trading_research.data_pipeline.daily_update import (
    execute_rqalpha_update_bundle,
    plan_daily_update,
    promote_active_snapshot,
    refresh_candidate_snapshot,
    validate_post_update_bundle,
)
from trading_research.qlib_research.training_data_lineage import validate_latest_training_data_lineage


class RQAlphaDailyUpdateTest(unittest.TestCase):
    def test_dry_run_and_post_update_validation_use_latest_trade_date_coverage(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            bundle = root / "bundle"
            _create_update_bundle(bundle)

            dry_run = plan_daily_update(bundle, target_latest_trade_date="2026-01-06")
            validation = validate_post_update_bundle(
                bundle,
                target_latest_trade_date="2026-01-06",
                check_bundle_result={"exit_code": 0, "stdout": "good bundle's day bar", "stderr": ""},
            )

        self.assertTrue(dry_run.ok)
        self.assertEqual(dry_run.current_latest_trade_date, "2026-01-06")
        self.assertEqual(dry_run.target_latest_trade_date, "2026-01-06")
        self.assertTrue(validation.ok)
        self.assertEqual(validation.reason, "post_update_bundle_valid")
        self.assertEqual(validation.latest_trade_date, "2026-01-06")
        self.assertIn("stocks.h5", validation.required_file_records)

    def test_skipped_update_records_official_command_without_executing(self):
        result = execute_rqalpha_update_bundle(
            "/Users/liuyuan/.rqalpha/bundle",
            execute=False,
            python_executable="/tmp/python",
            compression=True,
            concurrency=2,
            credential_source="env:RQDATAC_URI",
        )

        self.assertFalse(result.executed)
        self.assertEqual(result.command[:4], ("/tmp/python", "-m", "rqalpha", "update-bundle"))
        self.assertIn("/Users/liuyuan/.rqalpha", result.command)
        self.assertNotIn("secret", " ".join(result.command_redacted))

    def test_refresh_candidate_snapshot_and_promote_active_snapshot(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            bundle = root / "bundle"
            warehouse = root / "warehouse"
            provider = root / "provider"
            mapping = root / "mapping.yml"
            active = root / "active_snapshot.json"
            report = root / "report.json"
            _create_update_bundle(bundle)
            _write_mapping(mapping)

            candidate = refresh_candidate_snapshot(
                bundle_dir=bundle,
                warehouse_dir=warehouse,
                provider_dir=provider,
                field_mapping_path=mapping,
                max_instruments=2,
            )
            promotion = promote_active_snapshot(candidate, active, report, promote=True)

            active_payload = json.loads(active.read_text(encoding="utf-8"))

        self.assertTrue(candidate["provider_smoke"]["ok"])
        self.assertTrue(promotion.ok)
        self.assertTrue(promotion.promoted)
        self.assertEqual(active_payload["latest_trade_date"], "2026-01-06")
        self.assertEqual(active_payload["active_manifest_sha256"], candidate["manifest"]["rqalpha_bundle_manifest_sha256"])
        self.assertEqual(active_payload["active_warehouse_snapshot_id"], candidate["warehouse"]["warehouse_snapshot_id"])

    def test_latest_training_lineage_requires_promoted_active_snapshot(self):
        metadata = {
            "uses_latest_data": True,
            "training_provider": {
                "provider_kind": "rqalpha_derived_qlib_provider",
                "provider_id": "provider-1",
                "rqalpha_bundle_manifest_sha256": "manifest-1",
                "warehouse_snapshot_id": "warehouse-1",
                "qlib_provider_export_id": "provider-export-1",
                "latest_trade_date": "2026-01-06",
                "active_manifest_sha256": "manifest-1",
                "active_warehouse_snapshot_id": "warehouse-1",
                "active_qlib_provider_export_id": "provider-export-1",
            },
            "backtest_bundle": {"rqalpha_bundle_manifest_sha256": "manifest-1"},
            "daily_update": {"audit_path": "artifacts/data_updates/report.json"},
        }
        active = {
            "latest_trade_date": "2026-01-06",
            "active_manifest_sha256": "manifest-1",
            "active_warehouse_snapshot_id": "warehouse-1",
            "active_qlib_provider_export_id": "provider-export-1",
        }

        accepted = validate_latest_training_data_lineage(metadata, active, target_latest_trade_date="2026-01-06")
        lagged = validate_latest_training_data_lineage(metadata, active, target_latest_trade_date="2026-01-07")

        self.assertTrue(accepted.ok)
        self.assertEqual(accepted.reason, "latest_active_snapshot_lineage_valid")
        self.assertFalse(lagged.ok)
        self.assertEqual(lagged.reason, "active_snapshot_lagged_target_latest_trade_date")


def _create_update_bundle(bundle: Path) -> None:
    bundle.mkdir(parents=True)
    np.save(bundle / "trading_dates.npy", np.array([20260102, 20260105, 20260106], dtype=np.int64))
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
    _write_day_bar(bundle / "stocks.h5", "000001.XSHE")
    _write_day_bar(bundle / "indexes.h5", "000300.XSHG")
    for file_name in ("funds.h5", "futures.h5", "suspended_days.h5", "st_stock_days.h5"):
        with h5py.File(bundle / file_name, "w") as h5_file:
            h5_file.create_dataset("000001.XSHE", data=np.array([], dtype=np.int64))
    with h5py.File(bundle / "ex_cum_factor.h5", "w") as h5_file:
        dtype = np.dtype([("start_date", "<i8"), ("ex_cum_factor", "<f8")])
        h5_file.create_dataset("000001.XSHE", data=np.array([(20260102, 1.0)], dtype=dtype))
    with h5py.File(bundle / "dividends.h5", "w") as h5_file:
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
    with h5py.File(bundle / "split_factor.h5", "w") as h5_file:
        dtype = np.dtype(
            [
                ("ex_date", "<i8"),
                ("split_factor", "<f8"),
                ("split_coefficient_to", "<f8"),
                ("split_coefficient_from", "<f8"),
            ]
        )
        h5_file.create_dataset("000001.XSHE", data=np.array([], dtype=dtype))


def _write_day_bar(path: Path, code: str) -> None:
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
    with h5py.File(path, "w") as h5_file:
        h5_file.create_dataset(
            code,
            data=np.array(
                [
                    (20260102, 10.0, 10.5, 10.8, 9.9, 9.8, 11.0, 9.0, 100.0, 1050.0),
                    (20260105, 10.5, 11.0, 11.2, 10.2, 10.5, 11.5, 9.5, 200.0, 2200.0),
                    (20260106, 11.0, 11.2, 11.5, 10.8, 11.0, 12.0, 10.0, 300.0, 3360.0),
                ],
                dtype=dtype,
            ),
        )


def _write_mapping(path: Path) -> None:
    path.write_text(
        """
mapping_version: fixture
default_adjustment_policy: fixture_adjustment
default_status_policy: fixture_status
known_gaps: []
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    unittest.main()
