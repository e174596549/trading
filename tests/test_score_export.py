import tempfile
from pathlib import Path
import unittest

import pandas as pd

from trading_research.qlib_research.score_export import ScoreExportError, ScoreExportMetadata, write_score_export
from trading_research.tools.import_frozen_score import (
    build_metadata_for_kind,
    default_output_dir_for_kind,
    default_source_for_kind,
)


def metadata(source_path: Path) -> ScoreExportMetadata:
    return ScoreExportMetadata(
        model_name="alpha_high_vol_v1",
        model_version="gen_003_018_6b83555d",
        train_start="source_run_recorded_in_archive",
        train_end="source_run_recorded_in_archive",
        valid_start="source_run_recorded_in_archive",
        valid_end="source_run_recorded_in_archive",
        label_name="LABEL5",
        feature_set="frozen_alpha_high_vol_v1_features",
        data_version="fixture_data",
        recorder_id="fixture_recorder",
        source_type="test_series",
        source_path=str(source_path),
        source_sha256="fixture_sha256",
        strategy_name="frozen-alpha-high-vol-v1-csi300-csi500-hold5",
        genome="gen_003_018_6b83555d",
        stock_pool="csi300_csi500",
    )


class ScoreExportTest(unittest.TestCase):
    def test_normalizes_series_multiindex_to_standard_score_parquet(self):
        index = pd.MultiIndex.from_tuples(
            [("2026-01-02", "SH600000"), ("2026-01-02", "SZ000001")],
            names=["datetime", "instrument"],
        )
        prediction = pd.Series([0.8, 0.7], index=index, name="score")

        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            report = write_score_export(
                prediction=prediction,
                output_path=output_dir / "normalized_score.parquet",
                metadata_path=output_dir / "score_metadata.json",
                validation_report_path=output_dir / "score_validation_report.json",
                metadata=metadata(output_dir / "source.pkl"),
            )
            normalized = pd.read_parquet(output_dir / "normalized_score.parquet")

        self.assertEqual(report.row_count, 2)
        self.assertEqual(report.instrument_count, 2)
        self.assertEqual(
            list(normalized[["signal_date", "qlib_code", "score"]].columns), ["signal_date", "qlib_code", "score"]
        )
        self.assertEqual(normalized.loc[0, "strategy_name"], "frozen-alpha-high-vol-v1-csi300-csi500-hold5")

    def test_rejects_duplicate_score_rows(self):
        index = pd.MultiIndex.from_tuples(
            [("2026-01-02", "SH600000"), ("2026-01-02", "SH600000")],
            names=["datetime", "instrument"],
        )
        prediction = pd.Series([0.8, 0.7], index=index, name="score")

        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            with self.assertRaisesRegex(ScoreExportError, "duplicate_score_rows"):
                write_score_export(
                    prediction=prediction,
                    output_path=output_dir / "normalized_score.parquet",
                    metadata_path=output_dir / "score_metadata.json",
                    validation_report_path=output_dir / "score_validation_report.json",
                    metadata=metadata(output_dir / "source.pkl"),
                )

    def test_rejects_invalid_score_values(self):
        index = pd.MultiIndex.from_tuples([("2026-01-02", "SH600000")], names=["datetime", "instrument"])
        prediction = pd.Series([float("nan")], index=index, name="score")

        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            with self.assertRaisesRegex(ScoreExportError, "invalid_score_values"):
                write_score_export(
                    prediction=prediction,
                    output_path=output_dir / "normalized_score.parquet",
                    metadata_path=output_dir / "score_metadata.json",
                    validation_report_path=output_dir / "score_validation_report.json",
                    metadata=metadata(output_dir / "source.pkl"),
                )

    def test_rejects_missing_required_metadata(self):
        index = pd.MultiIndex.from_tuples([("2026-01-02", "SH600000")], names=["datetime", "instrument"])
        prediction = pd.Series([0.8], index=index, name="score")
        bad_metadata = metadata(Path("source.pkl"))
        bad_metadata = ScoreExportMetadata(**{**bad_metadata.to_columns(), "recorder_id": ""})

        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            with self.assertRaisesRegex(ScoreExportError, "score_metadata_missing_fields"):
                write_score_export(
                    prediction=prediction,
                    output_path=output_dir / "normalized_score.parquet",
                    metadata_path=output_dir / "score_metadata.json",
                    validation_report_path=output_dir / "score_validation_report.json",
                    metadata=bad_metadata,
                )

    def test_original_test_source_kind_is_marked_as_comparison_input(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "gen_003_018_6b83555d_label5_test.pkl"
            source.write_bytes(b"fixture")

            comparison = build_metadata_for_kind("original_test", source)
            main = build_metadata_for_kind("csi300_csi500", source)

        self.assertIn("signals/test", default_source_for_kind("original_test"))
        self.assertIn("frozen-alpha-high-vol-v1-original-test", default_output_dir_for_kind("original_test"))
        self.assertEqual(comparison.stock_pool, "original_test")
        self.assertEqual(comparison.source_type, "frozen_qlib_original_test_series")
        self.assertEqual(comparison.strategy_name, "frozen-alpha-high-vol-v1-original-test")
        self.assertEqual(main.stock_pool, "csi300_csi500")


if __name__ == "__main__":
    unittest.main()
