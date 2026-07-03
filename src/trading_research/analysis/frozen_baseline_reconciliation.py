from __future__ import annotations

from typing import Any

import pandas as pd


BASELINE_COLUMNS = (
    "baseline_name",
    "baseline_kind",
    "gate_definition",
    "date_start",
    "date_end",
    "signal_sha256",
    "stock_pool",
    "trading_days",
    "cash_exposure",
    "annualized_returns",
    "information_ratio",
    "max_drawdown",
    "turnover",
    "order_count",
    "difference_classification",
)


def build_frozen_baseline_reconciliation(
    rqalpha_result: dict[str, Any],
    frozen_archive_baseline: dict[str, Any] | None = None,
    local_q67_replay_baseline: dict[str, Any] | None = None,
) -> pd.DataFrame:
    rows = [
        _baseline_row(rqalpha_result, "current_rqalpha_validation", "rqalpha_result", "local_q67_high_vol_proxy", None)
    ]
    if frozen_archive_baseline is not None:
        rows.append(
            _baseline_row(
                frozen_archive_baseline,
                "frozen_archive",
                "archive_primary_regime",
                "primary_regime=high_vol",
                rqalpha_result,
            )
        )
    if local_q67_replay_baseline is not None:
        rows.append(
            _baseline_row(
                local_q67_replay_baseline,
                "local_q67_replay",
                "local_replay",
                "market_equal_weight_trailing_volatility_proxy_q67",
                rqalpha_result,
            )
        )
    return pd.DataFrame(rows, columns=BASELINE_COLUMNS)


def _baseline_row(
    payload: dict[str, Any],
    baseline_name: str,
    baseline_kind: str,
    gate_definition: str,
    current: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "baseline_name": payload.get("baseline_name", baseline_name),
        "baseline_kind": baseline_kind,
        "gate_definition": payload.get("gate_definition", gate_definition),
        "date_start": payload.get("date_start"),
        "date_end": payload.get("date_end"),
        "signal_sha256": payload.get("signal_sha256"),
        "stock_pool": payload.get("stock_pool"),
        "trading_days": payload.get("trading_days"),
        "cash_exposure": payload.get("cash_exposure"),
        "annualized_returns": payload.get("annualized_returns"),
        "information_ratio": payload.get("information_ratio"),
        "max_drawdown": payload.get("max_drawdown"),
        "turnover": payload.get("turnover"),
        "order_count": payload.get("order_count"),
        "difference_classification": _classify_difference(payload, current),
    }


def _classify_difference(payload: dict[str, Any], current: dict[str, Any] | None) -> str:
    if current is None:
        return "current_result"
    current_gate = current.get("gate_definition", "local_q67_high_vol_proxy")
    payload_gate = payload.get("gate_definition", "")
    if payload_gate and payload_gate != current_gate:
        return "门控定义差异"
    if payload.get("rqalpha_bundle_manifest_sha256") and payload.get("rqalpha_bundle_manifest_sha256") != current.get(
        "rqalpha_bundle_manifest_sha256"
    ):
        return "数据快照差异"
    if payload.get("execution_engine") and payload.get("execution_engine") != current.get("execution_engine"):
        return "预期执行引擎差异"
    return "未解决差异"
