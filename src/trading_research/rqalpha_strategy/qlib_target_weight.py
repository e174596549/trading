from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any, Mapping

import pandas as pd


class TargetWeightStrategyError(ValueError):
    pass


@dataclass(frozen=True)
class TargetPlan:
    target_by_trade_date: dict[str, pd.DataFrame]
    state_by_trade_date: dict[str, dict[str, Any]]
    universe: tuple[str, ...]
    start_date: str
    end_date: str


def load_target_plan(target_weights_path: str | Path, portfolio_state_path: str | Path) -> TargetPlan:
    targets = pd.read_parquet(target_weights_path)
    states = pd.read_parquet(portfolio_state_path)
    if states.empty:
        raise TargetWeightStrategyError("portfolio_state_empty")

    targets = targets.copy()
    states = states.copy()
    for frame in (targets, states):
        frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.strftime("%Y-%m-%d")
        frame["signal_date"] = pd.to_datetime(frame["signal_date"]).dt.strftime("%Y-%m-%d")

    target_by_trade_date = {
        trade_date: group.copy().reset_index(drop=True) for trade_date, group in targets.groupby("trade_date")
    }
    state_by_trade_date = {
        str(row["trade_date"]): row.to_dict() for _, row in states.sort_values("trade_date").iterrows()
    }
    universe = tuple(sorted(set(targets["rqalpha_code"].astype(str)))) if not targets.empty else ()
    return TargetPlan(
        target_by_trade_date=target_by_trade_date,
        state_by_trade_date=state_by_trade_date,
        universe=universe,
        start_date=str(states["trade_date"].min()),
        end_date=str(states["trade_date"].max()),
    )


def targets_for_state(plan: TargetPlan, trade_date: str) -> tuple[dict[str, float], dict[str, Any], pd.DataFrame]:
    state = plan.state_by_trade_date.get(trade_date)
    if state is None:
        return {}, {"portfolio_state": "no_signal", "state_reason": "trade_date_not_in_portfolio_state"}, pd.DataFrame()

    portfolio_state = state.get("portfolio_state")
    if portfolio_state in {"no_signal", "blocked"}:
        return {}, state, pd.DataFrame()
    if portfolio_state in {"cash_only", "forced_liquidation"}:
        return {}, state, pd.DataFrame()
    if portfolio_state != "target_ready":
        raise TargetWeightStrategyError(f"unsupported_portfolio_state:{portfolio_state}")

    rows = plan.target_by_trade_date.get(trade_date, pd.DataFrame()).copy()
    if rows.empty:
        raise TargetWeightStrategyError(f"target_ready_without_target_rows:{trade_date}")
    rows = rows[(rows.get("is_tradeable", True) == True) & (rows.get("is_st", False) == False) & (rows.get("is_suspended", False) == False)]
    target = {str(row["rqalpha_code"]): float(row["executable_target_weight"]) for _, row in rows.iterrows()}
    return target, state, rows


def audit_order_result(
    trade_date: str,
    signal_date: str | None,
    target_portfolio: Mapping[str, float],
    result: Mapping[str, Any],
    state: Mapping[str, Any],
    rows: pd.DataFrame,
) -> list[dict[str, Any]]:
    by_code = {str(row["rqalpha_code"]): row.to_dict() for _, row in rows.iterrows()} if not rows.empty else {}
    order_book_ids = sorted(set(target_portfolio) | set(result) | set(by_code))
    if not order_book_ids and state.get("portfolio_state") in {"cash_only", "forced_liquidation"}:
        order_book_ids = ["__CASH_ONLY__"]

    audit_rows: list[dict[str, Any]] = []
    for order_book_id in order_book_ids:
        value = result.get(order_book_id) if order_book_id != "__CASH_ONLY__" else None
        source_row = by_code.get(order_book_id, {})
        audit_rows.append(
            {
                "trade_date": trade_date,
                "signal_date": signal_date,
                "order_book_id": order_book_id,
                "target_weight": target_portfolio.get(order_book_id, 0.0),
                "desired_target_weight": source_row.get("desired_target_weight"),
                "executable_target_weight": source_row.get("executable_target_weight"),
                "portfolio_state": state.get("portfolio_state"),
                "state_reason": state.get("state_reason"),
                "result_type": "cash_only_request" if order_book_id == "__CASH_ONLY__" else _result_type(value),
                "order_id": _plain(getattr(value, "order_id", None)),
                "reject_reason": value if isinstance(value, str) else None,
                "status": _plain(getattr(value, "status", None)),
                "quantity": _plain(getattr(value, "quantity", None)),
                "price": _plain(getattr(value, "price", None)),
                "filled_quantity": _plain(getattr(value, "filled_quantity", None)),
            }
        )
    return audit_rows


def audit_order_request(
    trade_date: str,
    signal_date: str | None,
    target_portfolio: Mapping[str, float],
    state: Mapping[str, Any],
    rows: pd.DataFrame,
) -> list[dict[str, Any]]:
    if rows.empty and state.get("portfolio_state") in {"cash_only", "forced_liquidation"}:
        return [
            {
                "trade_date": trade_date,
                "signal_date": signal_date,
                "order_book_id": "__CASH_ONLY__",
                "target_weight": 0.0,
                "desired_target_weight": 0.0,
                "executable_target_weight": 0.0,
                "portfolio_state": state.get("portfolio_state"),
                "state_reason": state.get("state_reason"),
                "request_reason": "explicit_zero_stock_exposure",
            }
        ]

    request_rows: list[dict[str, Any]] = []
    for _, row in rows.iterrows():
        order_book_id = str(row["rqalpha_code"])
        request_rows.append(
            {
                "trade_date": trade_date,
                "signal_date": signal_date,
                "order_book_id": order_book_id,
                "target_weight": target_portfolio.get(order_book_id, 0.0),
                "desired_target_weight": row.get("desired_target_weight"),
                "executable_target_weight": row.get("executable_target_weight"),
                "portfolio_state": state.get("portfolio_state"),
                "state_reason": state.get("state_reason"),
                "request_reason": row.get("reason"),
            }
        )
    return request_rows


def make_strategy_callbacks(
    target_weights_path: str | Path,
    portfolio_state_path: str | Path,
    audit_store: dict[str, list[dict[str, Any]]],
):
    plan = load_target_plan(target_weights_path, portfolio_state_path)

    def init(context: Any) -> None:
        context.target_plan = plan
        audit_store.setdefault("daily_state", [])
        audit_store.setdefault("order_requests", [])
        audit_store.setdefault("order_submissions", [])
        try:
            from rqalpha.apis import update_universe

            update_universe(list(plan.universe))
        except Exception as exc:
            audit_store["daily_state"].append(
                {
                    "trade_date": None,
                    "portfolio_state": "universe_update_warning",
                    "state_reason": str(exc),
                    "universe_size": len(plan.universe),
                }
            )

    def open_auction(context: Any, bar_dict: Any) -> None:
        trade_date = _date_string(context.now.date())
        target_portfolio, state, rows = targets_for_state(context.target_plan, trade_date)
        state_row = dict(state)
        state_row["trade_date"] = trade_date
        state_row["target_count"] = len(target_portfolio)
        audit_store["daily_state"].append(state_row)

        portfolio_state = state.get("portfolio_state")
        if portfolio_state in {"no_signal", "blocked"}:
            return
        audit_store["order_requests"].extend(
            audit_order_request(
                trade_date=trade_date,
                signal_date=state.get("signal_date"),
                target_portfolio=target_portfolio,
                state=state,
                rows=rows,
            )
        )
        try:
            from rqalpha.apis import order_target_portfolio_smart

            result = order_target_portfolio_smart(target_portfolio)
        except Exception as exc:
            audit_store["order_submissions"].append(
                {
                    "trade_date": trade_date,
                    "signal_date": state.get("signal_date"),
                    "order_book_id": "__ORDER_API_ERROR__",
                    "portfolio_state": portfolio_state,
                    "result_type": type(exc).__name__,
                    "reject_reason": str(exc),
                }
            )
            return

        audit_store["order_submissions"].extend(
            audit_order_result(
                trade_date=trade_date,
                signal_date=state.get("signal_date"),
                target_portfolio=target_portfolio,
                result=result,
                state=state,
                rows=rows,
            )
        )

    return init, open_auction


def _date_string(value: date) -> str:
    return value.isoformat()


def _result_type(value: Any) -> str:
    if isinstance(value, str):
        return "reject_reason"
    if value is None:
        return "not_returned"
    return type(value).__name__


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "name"):
        return value.name
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            pass
    return str(value)
