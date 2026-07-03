from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


class ScoreNeutralizationError(ValueError):
    pass


@dataclass(frozen=True)
class NeutralizedScoreResult:
    scores: pd.DataFrame
    metadata: dict[str, Any]


def build_neutralized_scores(
    scores: pd.DataFrame,
    exposures: pd.DataFrame,
    industry_column: str = "industry",
    size_column: str = "market_cap",
    additional_exposure_columns: tuple[str, ...] = (),
) -> NeutralizedScoreResult:
    score_frame = _normalize_scores(scores)
    exposure_frame = _normalize_exposures(exposures, industry_column, size_column, additional_exposure_columns)
    merged = score_frame.merge(exposure_frame, on=["signal_date", "qlib_code"], how="left", validate="one_to_one")
    if merged[industry_column].isna().any():
        missing = int(merged[industry_column].isna().sum())
        raise ScoreNeutralizationError(f"neutralization_missing_industry:{missing}")

    output_rows = []
    for signal_date, group in merged.groupby("signal_date", sort=True):
        current = group.copy()
        current["score_raw"] = current["score"]
        current["score_industry_neutral"] = _demean_by_group(current["score"], current[industry_column])
        controls = (size_column,) + tuple(additional_exposure_columns)
        current["score_industry_size_neutral"] = _regression_residual(
            y=current["score"].astype(float),
            industry=current[industry_column].astype(str),
            controls=current[list(controls)].apply(pd.to_numeric, errors="coerce"),
        )
        current["neutralization_input_date"] = signal_date
        current["information_time"] = "signal_time_available"
        output_rows.append(current)

    result = (
        pd.concat(output_rows, ignore_index=True)
        if output_rows
        else merged.assign(
            score_raw=pd.Series(dtype=float),
            score_industry_neutral=pd.Series(dtype=float),
            score_industry_size_neutral=pd.Series(dtype=float),
        )
    )
    metadata = {
        "neutralization_versions": ["raw", "industry_neutral", "industry_size_neutral"],
        "industry_column": industry_column,
        "size_column": size_column,
        "additional_exposure_columns": list(additional_exposure_columns),
        "date_policy": "merge_on_signal_date_only",
        "information_time": "signal_time_available",
        "row_count": int(len(result)),
        "date_count": int(result["signal_date"].nunique()) if "signal_date" in result else 0,
    }
    return NeutralizedScoreResult(scores=result, metadata=metadata)


def _normalize_scores(scores: pd.DataFrame) -> pd.DataFrame:
    required = {"signal_date", "qlib_code", "score"}
    missing = required - set(scores.columns)
    if missing:
        raise ScoreNeutralizationError(f"neutralization_scores_missing_columns:{','.join(sorted(missing))}")
    frame = scores.copy()
    frame["signal_date"] = pd.to_datetime(frame["signal_date"]).dt.strftime("%Y-%m-%d")
    frame["qlib_code"] = frame["qlib_code"].astype(str)
    frame["score"] = pd.to_numeric(frame["score"], errors="coerce")
    if frame["score"].isna().any():
        raise ScoreNeutralizationError("neutralization_score_contains_nan")
    return frame


def _normalize_exposures(
    exposures: pd.DataFrame,
    industry_column: str,
    size_column: str,
    additional_exposure_columns: tuple[str, ...],
) -> pd.DataFrame:
    required = {"signal_date", "qlib_code", industry_column, size_column, *additional_exposure_columns}
    missing = required - set(exposures.columns)
    if missing:
        raise ScoreNeutralizationError(f"neutralization_exposures_missing_columns:{','.join(sorted(missing))}")
    frame = exposures[list(required)].copy()
    frame["signal_date"] = pd.to_datetime(frame["signal_date"]).dt.strftime("%Y-%m-%d")
    frame["qlib_code"] = frame["qlib_code"].astype(str)
    if frame.duplicated(["signal_date", "qlib_code"]).any():
        raise ScoreNeutralizationError("neutralization_exposures_duplicate_date_code")
    return frame


def _demean_by_group(values: pd.Series, groups: pd.Series) -> pd.Series:
    return values.astype(float) - values.astype(float).groupby(groups.astype(str)).transform("mean")


def _regression_residual(y: pd.Series, industry: pd.Series, controls: pd.DataFrame) -> pd.Series:
    if len(y) < 2:
        return y - y.mean()
    design = pd.get_dummies(industry.astype(str), prefix="industry", drop_first=False, dtype=float)
    for column in controls.columns:
        numeric = pd.to_numeric(controls[column], errors="coerce")
        if column == "market_cap":
            numeric = np.log(numeric.where(numeric > 0))
        numeric = numeric.replace([np.inf, -np.inf], np.nan)
        if numeric.notna().sum() == 0:
            continue
        filled = numeric.fillna(numeric.median())
        std = filled.std(ddof=0)
        design[column] = 0.0 if std == 0 else (filled - filled.mean()) / std
    design.insert(0, "intercept", 1.0)
    x = design.to_numpy(dtype=float)
    y_values = y.to_numpy(dtype=float)
    if x.shape[0] <= x.shape[1]:
        return _demean_by_group(y, industry)
    fitted = x @ np.linalg.lstsq(x, y_values, rcond=None)[0]
    return pd.Series(y_values - fitted, index=y.index)
