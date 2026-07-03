from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import pandas as pd


class ScoreDiagnosticsError(ValueError):
    pass


@dataclass(frozen=True)
class ScoreDiagnostics:
    row_count: int
    date_count: int
    instrument_count: int
    coverage: dict[str, Any]
    missing_rate: float
    ic: dict[str, Any]
    rank_ic: dict[str, Any]
    score_distribution: dict[str, float | int | None]
    topn_industry_concentration: dict[str, Any]
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_score_diagnostics(
    scores: pd.DataFrame,
    labels: pd.DataFrame | None = None,
    universe: pd.DataFrame | None = None,
    industry: pd.DataFrame | None = None,
    top_n: int = 10,
    metadata: dict[str, Any] | None = None,
) -> ScoreDiagnostics:
    frame = _normalize_scores(scores)
    label_frame = _normalize_optional(labels, value_columns=("label", "future_return"))
    universe_frame = _normalize_optional(universe)
    industry_frame = _normalize_optional(industry, value_columns=("industry", "industry_name", "industry_code"))

    coverage = _coverage(frame, universe_frame)
    ic_rows = _daily_ic(frame, label_frame, method="pearson")
    rank_ic_rows = _daily_ic(frame, label_frame, method="spearman")
    concentration = _topn_industry_concentration(frame, industry_frame, top_n=top_n)

    score_values = pd.to_numeric(frame["score"], errors="coerce")
    return ScoreDiagnostics(
        row_count=int(len(frame)),
        date_count=int(frame["signal_date"].nunique()),
        instrument_count=int(frame["qlib_code"].nunique()),
        coverage=coverage,
        missing_rate=float(score_values.isna().mean()) if len(score_values) else 0.0,
        ic=_summarize_ic(ic_rows),
        rank_ic=_summarize_ic(rank_ic_rows),
        score_distribution=_score_distribution(score_values),
        topn_industry_concentration=concentration,
        metadata=metadata or {},
    )


def _normalize_scores(scores: pd.DataFrame) -> pd.DataFrame:
    required = {"signal_date", "qlib_code", "score"}
    missing = required - set(scores.columns)
    if missing:
        raise ScoreDiagnosticsError(f"score_diagnostics_missing_columns:{','.join(sorted(missing))}")
    frame = scores.copy()
    frame["signal_date"] = pd.to_datetime(frame["signal_date"]).dt.strftime("%Y-%m-%d")
    frame["qlib_code"] = frame["qlib_code"].astype(str)
    frame["score"] = pd.to_numeric(frame["score"], errors="coerce")
    return frame


def _normalize_optional(frame: pd.DataFrame | None, value_columns: tuple[str, ...] = ()) -> pd.DataFrame | None:
    if frame is None:
        return None
    required = {"signal_date", "qlib_code"}
    missing = required - set(frame.columns)
    if missing:
        raise ScoreDiagnosticsError(f"diagnostics_optional_frame_missing_columns:{','.join(sorted(missing))}")
    normalized = frame.copy()
    normalized["signal_date"] = pd.to_datetime(normalized["signal_date"]).dt.strftime("%Y-%m-%d")
    normalized["qlib_code"] = normalized["qlib_code"].astype(str)
    if value_columns and not any(column in normalized.columns for column in value_columns):
        raise ScoreDiagnosticsError(f"diagnostics_optional_frame_missing_value_columns:{','.join(value_columns)}")
    return normalized


def _coverage(scores: pd.DataFrame, universe: pd.DataFrame | None) -> dict[str, Any]:
    actual = scores.groupby("signal_date")["qlib_code"].nunique().rename("actual_count").reset_index()
    if universe is None:
        return {
            "mode": "observed_only",
            "date_count": int(len(actual)),
            "min_count": int(actual["actual_count"].min()) if len(actual) else 0,
            "max_count": int(actual["actual_count"].max()) if len(actual) else 0,
            "mean_count": float(actual["actual_count"].mean()) if len(actual) else 0.0,
        }
    expected = universe.groupby("signal_date")["qlib_code"].nunique().rename("expected_count").reset_index()
    merged = expected.merge(actual, on="signal_date", how="left").fillna({"actual_count": 0})
    merged["coverage_ratio"] = merged["actual_count"] / merged["expected_count"].replace(0, pd.NA)
    return {
        "mode": "against_universe",
        "date_count": int(len(merged)),
        "min_ratio": float(merged["coverage_ratio"].min()) if len(merged) else 0.0,
        "mean_ratio": float(merged["coverage_ratio"].mean()) if len(merged) else 0.0,
        "missing_score_rows": int((merged["expected_count"] - merged["actual_count"]).clip(lower=0).sum()),
    }


def _daily_ic(scores: pd.DataFrame, labels: pd.DataFrame | None, method: str) -> pd.DataFrame:
    if labels is None:
        return pd.DataFrame(columns=["signal_date", "value", "sample_count"])
    label_column = "label" if "label" in labels.columns else "future_return"
    merged = scores.merge(
        labels[["signal_date", "qlib_code", label_column]], on=["signal_date", "qlib_code"], how="inner"
    )
    rows: list[dict[str, Any]] = []
    for signal_date, group in merged.groupby("signal_date", sort=True):
        clean = group[["score", label_column]].dropna()
        value = clean["score"].corr(clean[label_column], method=method) if len(clean) >= 2 else None
        rows.append({"signal_date": signal_date, "value": value, "sample_count": int(len(clean))})
    return pd.DataFrame(rows)


def _summarize_ic(rows: pd.DataFrame) -> dict[str, Any]:
    if rows.empty:
        return {"available": False, "date_count": 0, "mean": None, "std": None, "positive_ratio": None, "daily": []}
    values = pd.to_numeric(rows["value"], errors="coerce").dropna()
    return {
        "available": not values.empty,
        "date_count": int(len(values)),
        "mean": float(values.mean()) if len(values) else None,
        "std": float(values.std(ddof=0)) if len(values) else None,
        "positive_ratio": float((values > 0).mean()) if len(values) else None,
        "daily": rows.where(pd.notna(rows), None).to_dict("records"),
    }


def _score_distribution(values: pd.Series) -> dict[str, float | int | None]:
    clean = pd.to_numeric(values, errors="coerce").dropna()
    if clean.empty:
        return {
            "count": 0,
            "mean": None,
            "std": None,
            "min": None,
            "p25": None,
            "median": None,
            "p75": None,
            "max": None,
        }
    return {
        "count": int(len(clean)),
        "mean": float(clean.mean()),
        "std": float(clean.std(ddof=0)),
        "min": float(clean.min()),
        "p25": float(clean.quantile(0.25)),
        "median": float(clean.median()),
        "p75": float(clean.quantile(0.75)),
        "max": float(clean.max()),
    }


def _topn_industry_concentration(
    scores: pd.DataFrame,
    industry: pd.DataFrame | None,
    top_n: int,
) -> dict[str, Any]:
    if industry is None:
        return {"available": False, "reason": "industry_input_missing", "top_n": top_n, "daily": []}
    industry_column = (
        "industry"
        if "industry" in industry.columns
        else "industry_name" if "industry_name" in industry.columns else "industry_code"
    )
    merged = scores.merge(
        industry[["signal_date", "qlib_code", industry_column]], on=["signal_date", "qlib_code"], how="left"
    )
    rows: list[dict[str, Any]] = []
    for signal_date, group in merged.groupby("signal_date", sort=True):
        top = group.sort_values("score", ascending=False).head(top_n)
        counts = top[industry_column].fillna("missing_industry").value_counts()
        max_share = float(counts.iloc[0] / len(top)) if len(top) else 0.0
        rows.append(
            {
                "signal_date": signal_date,
                "top_n": int(len(top)),
                "max_industry": str(counts.index[0]) if len(counts) else None,
                "max_industry_share": max_share,
                "industry_count": int(len(counts)),
            }
        )
    daily = pd.DataFrame(rows)
    return {
        "available": True,
        "top_n": top_n,
        "mean_max_industry_share": float(daily["max_industry_share"].mean()) if len(daily) else 0.0,
        "daily": rows,
    }
