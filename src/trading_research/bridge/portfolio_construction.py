from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


class PortfolioConstructionError(ValueError):
    pass


@dataclass(frozen=True)
class PortfolioConstructionResult:
    target_weights: pd.DataFrame
    portfolio_state: pd.DataFrame
    audit: pd.DataFrame
    metadata: dict[str, Any]


def build_topk_equal_weight(
    scores: pd.DataFrame,
    portfolio_version: str = "top100_weekly_equal_weight",
    topk: int = 100,
    cash_buffer: float = 0.03,
    max_weight: float = 0.015,
    rebalance_frequency: str = "W",
    score_column: str = "score",
) -> PortfolioConstructionResult:
    frame = _normalize_scores(scores, score_column=score_column)
    frame = _filter_rebalance_dates(frame, rebalance_frequency=rebalance_frequency)
    target_rows: list[dict[str, Any]] = []
    state_rows: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []
    for (signal_date, trade_date), group in frame.groupby(["signal_date", "trade_date"], sort=True):
        ranked = group.sort_values([score_column, "rqalpha_code"], ascending=[False, True]).reset_index(drop=True)
        ranked["rank"] = ranked.index + 1
        selected = ranked.head(topk).copy()
        target_weight = _capped_equal_weight(len(selected), cash_buffer=cash_buffer, max_weight=max_weight)
        gross = float(target_weight * len(selected))
        state_reason = "topk_selected"
        if len(selected) < topk:
            state_reason = "candidate_count_below_topk"
        if len(selected) and target_weight >= max_weight and (1.0 - cash_buffer) / len(selected) > max_weight:
            state_reason = "max_weight_capped"
        for _, row in selected.iterrows():
            reason = "topk_selected"
            if state_reason == "max_weight_capped":
                reason = "topk_selected_weight_capped"
            payload = _target_row(
                row=row,
                portfolio_version=portfolio_version,
                target_weight=target_weight,
                action_type="rebalance",
                reason=reason,
                rank=int(row["rank"]),
            )
            target_rows.append(payload)
            audit_rows.append(
                {
                    "signal_date": signal_date,
                    "trade_date": trade_date,
                    "rqalpha_code": row["rqalpha_code"],
                    "rank": int(row["rank"]),
                    "selected": True,
                    "audit_reason": reason,
                }
            )
        state_rows.append(
            _state_row(
                signal_date=signal_date,
                trade_date=trade_date,
                portfolio_version=portfolio_version,
                portfolio_state="target_ready" if len(selected) else "blocked",
                gross=gross,
                selected_count=len(selected),
                executable_count=len(selected),
                blocked_count=max(topk - len(selected), 0),
                state_reason=state_reason if len(selected) else "no_candidates",
            )
        )
    return PortfolioConstructionResult(
        target_weights=pd.DataFrame(target_rows),
        portfolio_state=pd.DataFrame(state_rows),
        audit=pd.DataFrame(audit_rows),
        metadata={
            "construction": "topk_equal_weight",
            "topk": topk,
            "cash_buffer": cash_buffer,
            "max_weight": max_weight,
            "rebalance_frequency": rebalance_frequency,
            "score_column": score_column,
        },
    )


def build_topk_dropout(
    scores: pd.DataFrame,
    current_holdings: pd.DataFrame,
    portfolio_version: str = "topk_dropout",
    topk: int = 100,
    n_drop: int = 5,
    cash_buffer: float = 0.03,
    max_weight: float = 0.015,
    score_column: str = "score",
) -> PortfolioConstructionResult:
    frame = _normalize_scores(scores, score_column=score_column)
    holdings = _normalize_holdings(current_holdings)
    if frame[["signal_date", "trade_date"]].drop_duplicates().shape[0] != 1:
        raise PortfolioConstructionError("topk_dropout_requires_single_rebalance_group")

    signal_date = str(frame["signal_date"].iloc[0])
    trade_date = str(frame["trade_date"].iloc[0])
    ranked = frame.sort_values([score_column, "rqalpha_code"], ascending=[False, True]).reset_index(drop=True)
    ranked["rank"] = ranked.index + 1
    rank_by_code = dict(zip(ranked["rqalpha_code"], ranked["rank"]))
    holding_codes = list(holdings["rqalpha_code"])
    topk_codes = set(ranked.head(topk)["rqalpha_code"])
    sell_candidates = sorted(
        [code for code in holding_codes if code not in topk_codes],
        key=lambda code: rank_by_code.get(code, 10**9),
        reverse=True,
    )[:n_drop]
    keep_codes = [
        code for code in holding_codes if code not in set(sell_candidates) and code in set(ranked["rqalpha_code"])
    ]
    buy_slots = max(topk - len(keep_codes), 0)
    buy_limit = min(n_drop, buy_slots)
    buy_codes = [
        code for code in ranked["rqalpha_code"] if code not in set(keep_codes) and code not in set(holding_codes)
    ][:buy_limit]
    selected_codes = (keep_codes + buy_codes)[:topk]
    target_weight = _capped_equal_weight(len(selected_codes), cash_buffer=cash_buffer, max_weight=max_weight)

    target_rows = []
    audit_rows = []
    ranked_by_code = ranked.set_index("rqalpha_code", drop=False)
    for code in selected_codes:
        row = ranked_by_code.loc[code]
        action = "keep_existing_holding" if code in keep_codes else "buy_replacement"
        target_rows.append(
            _target_row(
                row=row,
                portfolio_version=portfolio_version,
                target_weight=target_weight,
                action_type="rebalance",
                reason=action,
                rank=int(row["rank"]),
            )
        )
        audit_rows.append(
            _dropout_audit(signal_date, trade_date, code, int(row["rank"]), code in holding_codes, action)
        )
    for code in sell_candidates:
        audit_rows.append(
            _dropout_audit(
                signal_date,
                trade_date,
                code,
                int(rank_by_code.get(code, 10**9)),
                True,
                "sell_dropped_holding",
            )
        )

    target_weights = pd.DataFrame(target_rows)
    gross = float(target_weights["target_weight"].sum()) if not target_weights.empty else 0.0
    state = pd.DataFrame(
        [
            _state_row(
                signal_date=signal_date,
                trade_date=trade_date,
                portfolio_version=portfolio_version,
                portfolio_state="target_ready",
                gross=gross,
                selected_count=len(selected_codes),
                executable_count=len(selected_codes),
                blocked_count=0,
                state_reason="topk_dropout_rebalanced",
            )
        ]
    )
    return PortfolioConstructionResult(
        target_weights=target_weights,
        portfolio_state=state,
        audit=pd.DataFrame(audit_rows),
        metadata={
            "construction": "topk_dropout",
            "topk": topk,
            "n_drop": n_drop,
            "cash_buffer": cash_buffer,
            "max_weight": max_weight,
            "sell_candidates": sell_candidates,
            "buy_candidates": buy_codes,
        },
    )


def _normalize_scores(scores: pd.DataFrame, score_column: str) -> pd.DataFrame:
    required = {"signal_date", "trade_date", "rqalpha_code", score_column}
    missing = required - set(scores.columns)
    if missing:
        raise PortfolioConstructionError(f"portfolio_scores_missing_columns:{','.join(sorted(missing))}")
    frame = scores.copy()
    frame["signal_date"] = pd.to_datetime(frame["signal_date"]).dt.strftime("%Y-%m-%d")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.strftime("%Y-%m-%d")
    frame["rqalpha_code"] = frame["rqalpha_code"].astype(str)
    frame[score_column] = pd.to_numeric(frame[score_column], errors="coerce")
    frame = frame[frame[score_column].notna()].copy()
    if "is_tradeable" in frame:
        frame = frame[frame["is_tradeable"].astype(bool)].copy()
    return frame


def _normalize_holdings(current_holdings: pd.DataFrame) -> pd.DataFrame:
    if "rqalpha_code" not in current_holdings.columns:
        raise PortfolioConstructionError("current_holdings_missing_rqalpha_code")
    frame = current_holdings.copy()
    frame["rqalpha_code"] = frame["rqalpha_code"].astype(str)
    if "current_weight" in frame:
        frame = frame[pd.to_numeric(frame["current_weight"], errors="coerce").fillna(0.0) > 0.0]
    return frame.drop_duplicates("rqalpha_code")


def _filter_rebalance_dates(frame: pd.DataFrame, rebalance_frequency: str) -> pd.DataFrame:
    if rebalance_frequency in {"D", "daily", None}:
        return frame
    if rebalance_frequency not in {"W", "weekly"}:
        raise PortfolioConstructionError(f"unsupported_rebalance_frequency:{rebalance_frequency}")
    dates = pd.DataFrame({"signal_date": sorted(frame["signal_date"].unique())})
    dates["period"] = pd.to_datetime(dates["signal_date"]).dt.to_period("W-FRI")
    selected_dates = set(dates.groupby("period")["signal_date"].min())
    return frame[frame["signal_date"].isin(selected_dates)].copy()


def _capped_equal_weight(count: int, cash_buffer: float, max_weight: float) -> float:
    if count <= 0:
        return 0.0
    return float(min((1.0 - cash_buffer) / count, max_weight))


def _target_row(
    row: pd.Series,
    portfolio_version: str,
    target_weight: float,
    action_type: str,
    reason: str,
    rank: int,
) -> dict[str, Any]:
    score = float(row.get("score", row.get("score_raw", 0.0)))
    return {
        "signal_date": row["signal_date"],
        "trade_date": row["trade_date"],
        "rqalpha_code": row["rqalpha_code"],
        "target_weight": target_weight,
        "desired_target_weight": target_weight,
        "executable_target_weight": target_weight,
        "score": score,
        "raw_score": row.get("raw_score", score),
        "neutral_score": row.get("neutral_score", row.get("score_industry_size_neutral", score)),
        "industry": row.get("industry"),
        "rank": rank,
        "model_version": row.get("model_version"),
        "portfolio_version": portfolio_version,
        "rebalance_flag": True,
        "action_type": action_type,
        "reason": reason,
        "is_tradeable": bool(row.get("is_tradeable", True)),
        "is_st": bool(row.get("is_st", False)),
        "is_suspended": bool(row.get("is_suspended", False)),
    }


def _state_row(
    signal_date: str,
    trade_date: str,
    portfolio_version: str,
    portfolio_state: str,
    gross: float,
    selected_count: int,
    executable_count: int,
    blocked_count: int,
    state_reason: str,
) -> dict[str, Any]:
    return {
        "signal_date": signal_date,
        "trade_date": trade_date,
        "portfolio_version": portfolio_version,
        "portfolio_state": portfolio_state,
        "target_gross_exposure": gross,
        "expected_cash_exposure": max(0.0, 1.0 - gross),
        "selected_count": int(selected_count),
        "executable_count": int(executable_count),
        "blocked_count": int(blocked_count),
        "state_reason": state_reason,
        "gate_source": "not_applicable",
        "gate_value": True,
    }


def _dropout_audit(
    signal_date: str,
    trade_date: str,
    code: str,
    rank: int,
    was_holding: bool,
    reason: str,
) -> dict[str, Any]:
    return {
        "signal_date": signal_date,
        "trade_date": trade_date,
        "rqalpha_code": code,
        "rank": rank,
        "was_holding": was_holding,
        "audit_reason": reason,
    }
