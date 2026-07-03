import tempfile
from pathlib import Path
import unittest

from trading_research.data_pipeline.qlib_provider_registry import (
    collect_qlib_provider_registry,
    validate_provider_snapshot,
)


class QlibProviderRegistryTest(unittest.TestCase):
    def test_collects_lightweight_provider_registry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "calendars").mkdir()
            (root / "calendars" / "day.txt").write_text("2026-01-02\n2026-01-05\n", encoding="utf-8")
            (root / "features" / "sh600000").mkdir(parents=True)
            (root / "features" / "sz000001").mkdir(parents=True)
            (root / "instruments").mkdir()
            (root / "instruments" / "all.txt").write_text("SH600000\nSZ000001\n", encoding="utf-8")

            registry = collect_qlib_provider_registry(
                provider_path=root,
                source_project_path="/tmp/qlib",
                collected_at_utc="2026-07-03T00:00:00+00:00",
            )

        self.assertEqual(registry.calendar_start, "2026-01-02")
        self.assertEqual(registry.calendar_end, "2026-01-05")
        self.assertEqual(registry.feature_dir_count, 2)
        self.assertTrue(registry.external_input_not_committed)
        self.assertEqual(registry.instruments["all.txt"]["row_count"], 2)

    def test_validates_calendar_tail_and_fingerprint_drift(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "calendars").mkdir()
            (root / "calendars" / "day.txt").write_text("2026-01-02\n2026-01-05\n", encoding="utf-8")
            (root / "features").mkdir()
            (root / "instruments").mkdir()
            registry = collect_qlib_provider_registry(provider_path=root)

        ok = validate_provider_snapshot(registry, expected_calendar_tail="2026-01-05")
        drift = validate_provider_snapshot(registry, expected_calendar_tail="2026-01-06")
        fingerprint_drift = validate_provider_snapshot(registry, expected_provider_fingerprint="different")

        self.assertTrue(ok.ok)
        self.assertEqual(drift.reason, "qlib_provider_calendar_tail_drift")
        self.assertEqual(fingerprint_drift.reason, "qlib_provider_fingerprint_drift")


if __name__ == "__main__":
    unittest.main()
