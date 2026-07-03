from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

import h5py
import pandas as pd

from trading_research.data_pipeline.instruments import InstrumentMappingError, qlib_to_rqalpha_code


class RQAlphaCoverageError(ValueError):
    pass


@dataclass(frozen=True)
class RQAlphaCoverageSummary:
    row_count: int
    instrument_count: int
    covered_instrument_count: int
    missing_instrument_count: int
    instruments_with_missing_trade_dates: int
    max_missing_trade_dates_count: int
    required_trade_date_count: int
    benchmark_rqalpha_code: str
    is_benchmark_available: bool

    def to_dict(self) -> dict[str, int | str | bool]:
        return asdict(self)


def build_rqalpha_data_coverage_report(
    qlib_codes: Iterable[str],
    required_trade_dates: Iterable[str],
    stocks_h5_path: str | Path,
    indexes_h5_path: str | Path,
    benchmark_code: str = "SH000300",
) -> tuple[pd.DataFrame, RQAlphaCoverageSummary]:
    dates = tuple(sorted(set(str(value) for value in required_trade_dates)))
    if not dates:
        raise RQAlphaCoverageError("required_trade_dates_empty")

    benchmark_rqalpha_code = qlib_to_rqalpha_code(benchmark_code)
    benchmark_available = _dataset_exists(indexes_h5_path, benchmark_rqalpha_code)

    rows: list[dict[str, object]] = []
    unique_codes = tuple(sorted(set(str(code) for code in qlib_codes)))
    with h5py.File(stocks_h5_path, "r") as stocks:
        for qlib_code in unique_codes:
            try:
                rqalpha_code = qlib_to_rqalpha_code(qlib_code)
            except InstrumentMappingError:
                rows.append(_missing_row(qlib_code, None, dates, benchmark_available, benchmark_rqalpha_code))
                continue

            if rqalpha_code not in stocks:
                rows.append(_missing_row(qlib_code, rqalpha_code, dates, benchmark_available, benchmark_rqalpha_code))
                continue

            available_dates = _dataset_dates(stocks[rqalpha_code])
            missing_dates = sorted(set(dates) - available_dates)
            rows.append(
                {
                    "qlib_code": qlib_code,
                    "rqalpha_code": rqalpha_code,
                    "in_rqalpha_bundle": True,
                    "has_price_data_start": min(available_dates) if available_dates else None,
                    "has_price_data_end": max(available_dates) if available_dates else None,
                    "missing_trade_dates_count": len(missing_dates),
                    "first_missing_trade_date": missing_dates[0] if missing_dates else None,
                    "last_missing_trade_date": missing_dates[-1] if missing_dates else None,
                    "is_benchmark_available": benchmark_available,
                    "benchmark_rqalpha_code": benchmark_rqalpha_code,
                }
            )

    report = pd.DataFrame(rows).sort_values(["in_rqalpha_bundle", "rqalpha_code"], ascending=[True, True])
    summary = RQAlphaCoverageSummary(
        row_count=len(report),
        instrument_count=len(unique_codes),
        covered_instrument_count=int(report["in_rqalpha_bundle"].sum()) if not report.empty else 0,
        missing_instrument_count=int((~report["in_rqalpha_bundle"]).sum()) if not report.empty else 0,
        instruments_with_missing_trade_dates=int((report["missing_trade_dates_count"] > 0).sum()) if not report.empty else 0,
        max_missing_trade_dates_count=int(report["missing_trade_dates_count"].max()) if not report.empty else 0,
        required_trade_date_count=len(dates),
        benchmark_rqalpha_code=benchmark_rqalpha_code,
        is_benchmark_available=benchmark_available,
    )
    return report, summary


def load_score_codes_and_dates(score_path: str | Path, date_column: str = "signal_date") -> tuple[list[str], list[str]]:
    score = pd.read_parquet(score_path, columns=[date_column, "qlib_code"])
    dates = pd.to_datetime(score[date_column]).dt.strftime("%Y-%m-%d").unique().tolist()
    codes = score["qlib_code"].astype(str).unique().tolist()
    return codes, dates


def _missing_row(
    qlib_code: str,
    rqalpha_code: str | None,
    dates: tuple[str, ...],
    benchmark_available: bool,
    benchmark_rqalpha_code: str,
) -> dict[str, object]:
    return {
        "qlib_code": qlib_code,
        "rqalpha_code": rqalpha_code,
        "in_rqalpha_bundle": False,
        "has_price_data_start": None,
        "has_price_data_end": None,
        "missing_trade_dates_count": len(dates),
        "first_missing_trade_date": dates[0],
        "last_missing_trade_date": dates[-1],
        "is_benchmark_available": benchmark_available,
        "benchmark_rqalpha_code": benchmark_rqalpha_code,
    }


def _dataset_exists(h5_path: str | Path, key: str) -> bool:
    with h5py.File(h5_path, "r") as store:
        return key in store


def _dataset_dates(dataset: h5py.Dataset) -> set[str]:
    return {_format_rqalpha_datetime(value) for value in dataset["datetime"][:]}


def _format_rqalpha_datetime(value: int) -> str:
    return datetime.strptime(str(int(value))[:8], "%Y%m%d").strftime("%Y-%m-%d")
