import tempfile
from pathlib import Path
import unittest
import zipfile

from trading_research.tools.source_audit import hash_zip_entries, inspect_rqalpha_source, package_gaps, parse_freeze


class SourceAuditTest(unittest.TestCase):
    def test_parse_freeze_extracts_versions(self):
        packages = parse_freeze(
            "pandas==2.3.3\n"
            "numpy==2.0.2\n"
            "rqalpha @ file:///tmp/rqalpha-master.zip#sha256=abc\n"
            "# comment\n"
        )

        self.assertEqual(
            packages,
            {
                "pandas": "2.3.3",
                "numpy": "2.0.2",
                "rqalpha": "file:///tmp/rqalpha-master.zip#sha256=abc",
            },
        )

    def test_package_gaps_reports_presence(self):
        packages = {"rqalpha": "1.0", "pandas": "2.3.3"}

        self.assertEqual(package_gaps(packages, ["rqalpha", "duckdb"]), {"rqalpha": True, "duckdb": False})

    def test_hash_zip_entries_hashes_existing_member(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_path = Path(temp_dir) / "sample.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("root/file.txt", "hello")

            result = hash_zip_entries(archive_path, ["root/file.txt", "missing.txt"])

        self.assertTrue(result["exists"])
        self.assertTrue(result["entries"]["root/file.txt"]["exists"])
        self.assertFalse(result["entries"]["missing.txt"]["exists"])

    def test_inspect_rqalpha_source_handles_missing_archive(self):
        result = inspect_rqalpha_source(Path("/path/not/exist.zip"))

        self.assertFalse(result["daily_next_bar_downgrade_detected"])


if __name__ == "__main__":
    unittest.main()
