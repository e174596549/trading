from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


STYLE_EXPOSURE_COLUMNS = ("market_cap", "liquidity", "volatility", "momentum", "value", "dividend")


class ExposureAuditError(ValueError):
    pass


@dataclass(frozen=True)
class ExposureAuditResult:
    industry_weights: pd.DataFrame
    style_exposures: pd.DataFrame
    caveats: tuple[str, ...]
    metadata: dict[str, Any]


def build_exposure_audit(
    positions: pd.DataFrame,
    exposures: pd.DataFrame,
    benchmark_positions: pd.DataFrame | None = None,
    style_columns: tuple[str, ...] = STYLE_EXPOSURE_COLUMNS,
) -> ExposureAuditResult:
    position_frame = _normalize_positions(positions)
    exposure_frame = _normalize_exposures(exposures)
    caveats = _missing_input_caveats(exposure_frame, style_columns)
    merged = position_frame.merge(exposure_frame, on=["trade_date", "rqalpha_code"], how="left")
    missing_exposure_rows = int(merged["industry"].isna().sum()) if "industry" in merged else len(merged)
    if missing_exposure_rows:
        caveats.append(f"missing_exposure_rows:{missing_exposure_rows}")

    industry_weights = _industry_weights(merged)
    if benchmark_positions is not None and not industry_weights.empty:
        benchmark = _normalize_positions(benchmark_positions)
        benchmark_merged = benchmark.merge(exposure_frame, on=["trade_date", "rqalpha_code"], how="left")
        benchmark_industry = _industry_weights(benchmark_merged).rename(columns={"weight": "benchmark_weight"})
        industry_weights = industry_weights.merge(
            benchmark_industry[["trade_date", "industry", "benchmark_weight"]],
            on=["trade_date", "industry"],
            how="left",
        )
        industry_weights["benchmark_weight"] = industry_weights["benchmark_weight"].fillna(0.0)
        industry_weights["industry_deviation"] = industry_weights["weight"] - industry_weights["benchmark_weight"]
    else:
        industry_weights["benchmark_weight"] = None
        industry_weights["industry_deviation"] = None

    style_exposures = _style_exposures(merged, style_columns)
    return ExposureAuditResult(
        industry_weights=industry_weights,
        style_exposures=style_exposures,
        caveats=tuple(caveats),
        metadata={
            "style_columns": list(style_columns),
            "position_rows": int(len(position_frame)),
            "exposure_rows": int(len(exposure_frame)),
            "missing_exposure_rows": missing_exposure_rows,
        },
    )


def _normalize_positions(positions: pd.DataFrame) -> pd.DataFrame:
    rename_map = {"date": "trade_date", "order_book_id": "rqalpha_code", "actual_position_weight": "weight"}
    frame = positions.rename(
        columns={key: value for key, value in rename_map.items() if key in positions.columns}
    ).copy()
    required = {"trade_date", "rqalpha_code", "weight"}
    missing = required - set(frame.columns)
    if missing:
        raise ExposureAuditError(f"positions_missing_columns:{','.join(sorted(missing))}")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.strftime("%Y-%m-%d")
    frame["rqalpha_code"] = frame["rqalpha_code"].astype(str)
    frame["weight"] = pd.to_numeric(frame["weight"], errors="coerce").fillna(0.0)
    return frame


def _normalize_exposures(exposures: pd.DataFrame) -> pd.DataFrame:
    rename_map = {"date": "trade_date", "order_book_id": "rqalpha_code", "industry_name": "industry"}
    frame = exposures.rename(
        columns={key: value for key, value in rename_map.items() if key in exposures.columns}
    ).copy()
    required = {"trade_date", "rqalpha_code"}
    missing = required - set(frame.columns)
    if missing:
        raise ExposureAuditError(f"exposures_missing_columns:{','.join(sorted(missing))}")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.strftime("%Y-%m-%d")
    frame["rqalpha_code"] = frame["rqalpha_code"].astype(str)
    if "industry" not in frame:
        frame["industry"] = pd.NA
    return frame


def _missing_input_caveats(exposures: pd.DataFrame, style_columns: tuple[str, ...]) -> list[str]:
    caveats = []
    if "industry" not in exposures or exposures["industry"].isna().all():
        caveats.append("missing_input:industry")
    for column in style_columns:
        if column not in exposures:
            caveats.append(f"missing_input:{column}")
    return caveats


def _industry_weights(merged: pd.DataFrame) -> pd.DataFrame:
    if merged.empty:
        return pd.DataFrame(columns=["trade_date", "industry", "weight"])
    frame = merged.copy()
    frame["industry"] = frame["industry"].fillna("missing_industry")
    return (
        frame.groupby(["trade_date", "industry"], as_index=False)
        .agg(weight=("weight", "sum"))
        .sort_values(["trade_date", "industry"])
        .reset_index(drop=True)
    )


def _style_exposures(merged: pd.DataFrame, style_columns: tuple[str, ...]) -> pd.DataFrame:
    rows = []
    for trade_date, group in merged.groupby("trade_date", sort=True):
        row: dict[str, Any] = {"trade_date": trade_date}
        weights = group["weight"].fillna(0.0)
        total_weight = float(weights.sum())
        for column in style_columns:
            if column not in group:
                row[column] = None
                continue
            values = pd.to_numeric(group[column], errors="coerce")
            row[column] = float((values.fillna(0.0) * weights).sum() / total_weight) if total_weight else None
        rows.append(row)
    return pd.DataFrame(rows)
