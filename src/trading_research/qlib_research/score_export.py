from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import subprocess
import sys
from typing import Any, Mapping

import pandas as pd

from trading_research.utils.hashing import sha256_file


REQUIRED_SCORE_METADATA_FIELDS = {
    "model_name",
    "model_version",
    "train_start",
    "train_end",
    "valid_start",
    "valid_end",
    "label_name",
    "feature_set",
    "data_version",
    "recorder_id",
}


class ScoreExportError(ValueError):
    pass


@dataclass(frozen=True)
class ScoreExportMetadata:
    model_name: str
    model_version: str
    train_start: str
    train_end: str
    valid_start: str
    valid_end: str
    label_name: str
    feature_set: str
    data_version: str
    recorder_id: str
    source_type: str
    source_path: str
    source_sha256: str
    data_handler_source: str | None = None
    preprocess_source: str | None = None
    strategy_name: str | None = None
    genome: str | None = None
    stock_pool: str | None = None

    def to_columns(self) -> dict[str, Any]:
        return {field: value for field, value in asdict(self).items() if value is not None}


@dataclass(frozen=True)
class ScoreExportReport:
    row_count: int
    instrument_count: int
    date_start: str
    date_end: str
    source_path: str
    source_sha256: str
    output_path: str
    output_sha256: str
    source_object_type: str
    source_score_name: str | None
    source_index_names: tuple[str | None, ...]
    metadata_path: str
    validation_report_path: str
    reader_python: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["source_index_names"] = list(self.source_index_names)
        return data


def normalize_prediction(prediction: pd.Series | pd.DataFrame, metadata: ScoreExportMetadata) -> pd.DataFrame:
    _validate_metadata(metadata)
    frame, score_name, index_names = _prediction_to_frame(prediction)
    _validate_score_frame(frame)

    for field, value in metadata.to_columns().items():
        frame[field] = value

    frame = frame.sort_values(["signal_date", "qlib_code"]).reset_index(drop=True)
    frame.attrs["source_score_name"] = score_name
    frame.attrs["source_index_names"] = tuple(index_names)
    return frame


def write_score_export(
    prediction: pd.Series | pd.DataFrame,
    output_path: str | Path,
    metadata_path: str | Path,
    validation_report_path: str | Path,
    metadata: ScoreExportMetadata,
    reader_python: str | None = None,
) -> ScoreExportReport:
    output = Path(output_path)
    metadata_output = Path(metadata_path)
    validation_output = Path(validation_report_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    metadata_output.parent.mkdir(parents=True, exist_ok=True)
    validation_output.parent.mkdir(parents=True, exist_ok=True)

    frame = normalize_prediction(prediction, metadata)
    frame.to_parquet(output, index=False)

    report = _build_report(
        frame=frame,
        metadata=metadata,
        output_path=output,
        metadata_path=metadata_output,
        validation_report_path=validation_output,
        source_object_type=type(prediction).__name__,
        reader_python=reader_python or sys.executable,
    )
    metadata_output.write_text(json.dumps({"metadata": metadata.to_columns(), "report": report.to_dict()}, indent=2) + "\n")
    validation_output.write_text(json.dumps(report.to_dict(), indent=2) + "\n")
    return report


def import_frozen_signal(
    source_path: str | Path,
    output_dir: str | Path,
    metadata: ScoreExportMetadata,
    reader_python: str | Path | None = None,
) -> ScoreExportReport:
    source = Path(source_path)
    output = Path(output_dir) / "normalized_score.parquet"
    metadata_output = Path(output_dir) / "score_metadata.json"
    validation_output = Path(output_dir) / "score_validation_report.json"

    try:
        prediction = pd.read_pickle(source)
    except Exception as exc:
        if reader_python is None:
            raise ScoreExportError(f"read_pickle_failed:{exc}") from exc
        return _import_with_external_reader(
            source_path=source,
            output_path=output,
            metadata_path=metadata_output,
            validation_report_path=validation_output,
            metadata=metadata,
            reader_python=Path(reader_python),
        )

    return write_score_export(
        prediction=prediction,
        output_path=output,
        metadata_path=metadata_output,
        validation_report_path=validation_output,
        metadata=metadata,
    )


def _prediction_to_frame(prediction: pd.Series | pd.DataFrame) -> tuple[pd.DataFrame, str | None, tuple[str | None, ...]]:
    if isinstance(prediction, pd.Series):
        score_name = prediction.name or "score"
        frame = prediction.rename("score").reset_index()
        index_names = tuple(prediction.index.names)
    elif isinstance(prediction, pd.DataFrame):
        if "score" not in prediction.columns:
            raise ScoreExportError("score_column_missing")
        score_name = "score"
        frame = prediction.reset_index() if isinstance(prediction.index, pd.MultiIndex) else prediction.copy()
        index_names = tuple(prediction.index.names)
    else:
        raise ScoreExportError(f"unsupported_prediction_type:{type(prediction).__name__}")

    frame = _rename_score_columns(frame)
    return frame[["signal_date", "qlib_code", "score"]].copy(), score_name, index_names


def _rename_score_columns(frame: pd.DataFrame) -> pd.DataFrame:
    rename_map = {
        "datetime": "signal_date",
        "date": "signal_date",
        "instrument": "qlib_code",
        "symbol": "qlib_code",
    }
    renamed = frame.rename(columns={key: value for key, value in rename_map.items() if key in frame.columns})
    missing = {"signal_date", "qlib_code", "score"} - set(renamed.columns)
    if missing:
        raise ScoreExportError(f"score_frame_missing_columns:{','.join(sorted(missing))}")

    renamed["signal_date"] = pd.to_datetime(renamed["signal_date"]).dt.strftime("%Y-%m-%d")
    renamed["qlib_code"] = renamed["qlib_code"].astype(str)
    renamed["score"] = pd.to_numeric(renamed["score"], errors="coerce")
    return renamed


def _validate_score_frame(frame: pd.DataFrame) -> None:
    duplicate_count = int(frame.duplicated(["signal_date", "qlib_code"]).sum())
    if duplicate_count:
        raise ScoreExportError(f"duplicate_score_rows:{duplicate_count}")

    invalid_score_count = sum(not math.isfinite(float(value)) for value in frame["score"])
    if invalid_score_count:
        raise ScoreExportError(f"invalid_score_values:{invalid_score_count}")


def _validate_metadata(metadata: ScoreExportMetadata) -> None:
    values = metadata.to_columns()
    missing = sorted(field for field in REQUIRED_SCORE_METADATA_FIELDS if not values.get(field))
    if missing:
        raise ScoreExportError(f"score_metadata_missing_fields:{','.join(missing)}")


def _build_report(
    frame: pd.DataFrame,
    metadata: ScoreExportMetadata,
    output_path: Path,
    metadata_path: Path,
    validation_report_path: Path,
    source_object_type: str,
    reader_python: str,
) -> ScoreExportReport:
    return ScoreExportReport(
        row_count=int(len(frame)),
        instrument_count=int(frame["qlib_code"].nunique()),
        date_start=str(frame["signal_date"].min()),
        date_end=str(frame["signal_date"].max()),
        source_path=metadata.source_path,
        source_sha256=metadata.source_sha256,
        output_path=str(output_path),
        output_sha256=sha256_file(output_path),
        source_object_type=source_object_type,
        source_score_name=frame.attrs.get("source_score_name"),
        source_index_names=tuple(frame.attrs.get("source_index_names") or ()),
        metadata_path=str(metadata_path),
        validation_report_path=str(validation_report_path),
        reader_python=reader_python,
    )


def _import_with_external_reader(
    source_path: Path,
    output_path: Path,
    metadata_path: Path,
    validation_report_path: Path,
    metadata: ScoreExportMetadata,
    reader_python: Path,
) -> ScoreExportReport:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    script = r"""
import json
import math
from pathlib import Path
import sys

import pandas as pd

source = Path(sys.argv[1])
output = Path(sys.argv[2])
metadata = json.loads(sys.argv[3])

prediction = pd.read_pickle(source)
if isinstance(prediction, pd.Series):
    score_name = prediction.name or "score"
    frame = prediction.rename("score").reset_index()
    index_names = list(prediction.index.names)
    source_object_type = "Series"
elif isinstance(prediction, pd.DataFrame):
    if "score" not in prediction.columns:
        raise SystemExit("score_column_missing")
    score_name = "score"
    frame = prediction.reset_index() if isinstance(prediction.index, pd.MultiIndex) else prediction.copy()
    index_names = list(prediction.index.names)
    source_object_type = "DataFrame"
else:
    raise SystemExit(f"unsupported_prediction_type:{type(prediction).__name__}")

rename_map = {"datetime": "signal_date", "date": "signal_date", "instrument": "qlib_code", "symbol": "qlib_code"}
frame = frame.rename(columns={k: v for k, v in rename_map.items() if k in frame.columns})
missing = {"signal_date", "qlib_code", "score"} - set(frame.columns)
if missing:
    raise SystemExit("score_frame_missing_columns:" + ",".join(sorted(missing)))

frame = frame[["signal_date", "qlib_code", "score"]].copy()
frame["signal_date"] = pd.to_datetime(frame["signal_date"]).dt.strftime("%Y-%m-%d")
frame["qlib_code"] = frame["qlib_code"].astype(str)
frame["score"] = pd.to_numeric(frame["score"], errors="coerce")
duplicate_count = int(frame.duplicated(["signal_date", "qlib_code"]).sum())
invalid_score_count = sum(not math.isfinite(float(value)) for value in frame["score"])
if duplicate_count:
    raise SystemExit(f"duplicate_score_rows:{duplicate_count}")
if invalid_score_count:
    raise SystemExit(f"invalid_score_values:{invalid_score_count}")

for field, value in metadata.items():
    if value is not None:
        frame[field] = value

frame = frame.sort_values(["signal_date", "qlib_code"]).reset_index(drop=True)
output.parent.mkdir(parents=True, exist_ok=True)
frame.to_parquet(output, index=False)
print(json.dumps({
    "row_count": int(len(frame)),
    "instrument_count": int(frame["qlib_code"].nunique()),
    "date_start": str(frame["signal_date"].min()),
    "date_end": str(frame["signal_date"].max()),
    "source_object_type": source_object_type,
    "source_score_name": score_name,
    "source_index_names": index_names,
}, ensure_ascii=False))
"""
    process = subprocess.run(
        [str(reader_python), "-c", script, str(source_path), str(output_path), json.dumps(metadata.to_columns())],
        check=False,
        text=True,
        capture_output=True,
    )
    if process.returncode != 0:
        raise ScoreExportError(f"external_reader_failed:{process.stderr.strip() or process.stdout.strip()}")

    summary = json.loads(process.stdout.strip().splitlines()[-1])
    frame = pd.read_parquet(output_path, columns=["signal_date", "qlib_code", "score"])
    frame.attrs["source_score_name"] = summary.get("source_score_name")
    frame.attrs["source_index_names"] = tuple(summary.get("source_index_names") or ())
    report = _build_report(
        frame=frame,
        metadata=metadata,
        output_path=output_path,
        metadata_path=metadata_path,
        validation_report_path=validation_report_path,
        source_object_type=summary.get("source_object_type", "unknown"),
        reader_python=str(reader_python),
    )
    metadata_path.write_text(json.dumps({"metadata": metadata.to_columns(), "report": report.to_dict()}, indent=2) + "\n")
    validation_report_path.write_text(json.dumps(report.to_dict(), indent=2) + "\n")
    return report
