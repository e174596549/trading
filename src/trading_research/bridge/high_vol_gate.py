from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Iterable

import pandas as pd

from trading_research.utils.hashing import sha256_file


class HighVolGateError(ValueError):
    pass


LOCAL_Q67_GATE_SOURCE = "local_q67_market_equal_weight_trailing_volatility_proxy"
DEFAULT_GATE_DATE = "signal_date"


@dataclass(frozen=True)
class HighVolGateMetadata:
    source_path: str
    source_sha256: str
    gate_source: str = LOCAL_Q67_GATE_SOURCE
    default_gate_date: str = DEFAULT_GATE_DATE
    trade_date_gate_allowed: bool = False
    archive_primary_regime_equivalent: bool = False
    note: str = (
        "本地 q67 high-vol 代理基于 market_equal_weight_trailing_volatility_proxy，"
        "不等同于冻结归档源项目的 primary_regime=high_vol 原始状态。"
    )

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def load_high_vol_gate(path: str | Path) -> tuple[pd.DataFrame, HighVolGateMetadata]:
    gate_path = Path(path)
    gate = pd.read_csv(gate_path)
    missing = {"date", "high_vol"} - set(gate.columns)
    if missing:
        raise HighVolGateError(f"high_vol_gate_missing_columns:{','.join(sorted(missing))}")

    gate = gate.copy()
    gate["signal_date"] = pd.to_datetime(gate["date"]).dt.strftime("%Y-%m-%d")
    gate["gate_value"] = gate["high_vol"].astype(bool)
    gate = gate.drop_duplicates("signal_date", keep="last").sort_values("signal_date")

    metadata = HighVolGateMetadata(source_path=str(gate_path), source_sha256=sha256_file(gate_path))
    return gate, metadata


def build_high_vol_gate_state(
    gate: pd.DataFrame,
    signal_dates: Iterable[str],
    metadata: HighVolGateMetadata,
) -> pd.DataFrame:
    dates = pd.DataFrame({"signal_date": sorted(set(str(value) for value in signal_dates))})
    merged = dates.merge(gate[["signal_date", "gate_value"]], on="signal_date", how="left")
    missing_gate = merged["gate_value"].isna()
    if missing_gate.any():
        missing_dates = merged.loc[missing_gate, "signal_date"].head(5).tolist()
        raise HighVolGateError(f"high_vol_gate_missing_dates:{','.join(missing_dates)}")

    merged["portfolio_state"] = merged["gate_value"].map({True: "eligible_for_stock_exposure", False: "cash_only"})
    merged["state_reason"] = merged["gate_value"].map({True: "high_vol_gate_open", False: "non_high_vol_signal_date"})
    merged["gate_source"] = metadata.gate_source
    merged["default_gate_date"] = metadata.default_gate_date
    merged["trade_date_gate_allowed"] = metadata.trade_date_gate_allowed
    return merged


def write_high_vol_gate_outputs(
    gate_state: pd.DataFrame,
    metadata: HighVolGateMetadata,
    output_csv: str | Path,
    metadata_json: str | Path,
) -> None:
    output = Path(output_csv)
    meta_output = Path(metadata_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    meta_output.parent.mkdir(parents=True, exist_ok=True)
    gate_state.to_csv(output, index=False)
    payload = {
        "metadata": metadata.to_dict(),
        "row_count": int(len(gate_state)),
        "high_vol_signal_dates": int(gate_state["gate_value"].sum()),
        "cash_only_signal_dates": int((~gate_state["gate_value"]).sum()),
        "date_start": str(gate_state["signal_date"].min()) if not gate_state.empty else None,
        "date_end": str(gate_state["signal_date"].max()) if not gate_state.empty else None,
    }
    meta_output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
