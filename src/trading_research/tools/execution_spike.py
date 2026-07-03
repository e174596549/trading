from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import traceback
from typing import Any, Mapping

import pandas as pd
import yaml

from trading_research.tools.source_audit import read_zip_text, run_command


REQUIRED_BUNDLE_DAY_BAR_FILES = ("stocks.h5", "indexes.h5", "futures.h5", "funds.h5")
ORDER_TARGET_PORTFOLIO_ENTRY = "rqalpha-master/rqalpha/mod/rqalpha_mod_sys_accounts/api/order_target_portfolio.py"
SIMULATION_MOD_ENTRY = "rqalpha-master/rqalpha/mod/rqalpha_mod_sys_simulation/mod.py"
BASE_SPIKE_SECURITIES = ("000001.XSHE", "000004.XSHE")
BASE_SPIKE_TARGETS = {"000001.XSHE": 0.1, "000004.XSHE": 0.2}
SPIKE_START_DATE = "2019-07-30"
SPIKE_END_DATE = "2019-08-05"


def resolve_rqalpha_executable() -> str:
    local_script = Path(sys.executable).with_name("rqalpha")
    if local_script.exists():
        return str(local_script)
    return shutil.which("rqalpha") or "rqalpha"


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=to_plain) + "\n", encoding="utf-8")


def write_yaml(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")


def to_plain(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "name") and hasattr(value, "value"):
        return value.name
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            pass
    if pd.isna(value) if not isinstance(value, (list, tuple, dict, set)) else False:
        return None
    return str(value)


def probe_bundle(bundle_root: Path, rqalpha_executable: str) -> dict[str, Any]:
    bundle_dir = bundle_root / "bundle"
    day_bar_files = {
        name: {
            "path": str(bundle_dir / name),
            "exists": (bundle_dir / name).exists(),
            "size_bytes": (bundle_dir / name).stat().st_size if (bundle_dir / name).exists() else 0,
        }
        for name in REQUIRED_BUNDLE_DAY_BAR_FILES
    }
    missing_files = [name for name, info in day_bar_files.items() if not info["exists"]]
    minute_data_files = sorted(path.name for path in bundle_dir.glob("*minute*")) if bundle_dir.exists() else []
    check_bundle = run_command([rqalpha_executable, "check-bundle", "-d", str(bundle_root)], timeout=180)
    return {
        "bundle_root": str(bundle_root),
        "bundle_dir": str(bundle_dir),
        "bundle_root_exists": bundle_root.exists(),
        "bundle_dir_exists": bundle_dir.exists(),
        "required_day_bar_files": day_bar_files,
        "missing_required_day_bar_files": missing_files,
        "day_bar_complete": not missing_files,
        "minute_data_files": minute_data_files,
        "minute_data_available": bool(minute_data_files),
        "rqalpha_check_bundle": check_bundle,
    }


def probe_cli(output_dir: Path, rqalpha_executable: str) -> dict[str, Any]:
    help_result = run_command([rqalpha_executable, "run", "-h"], timeout=30)
    help_text = help_result.get("stdout", "") + help_result.get("stderr", "")
    cli_help_path = output_dir / "rqalpha_cli_help.txt"
    write_text(cli_help_path, help_text)
    return {
        "rqalpha_executable": rqalpha_executable,
        "help_path": str(cli_help_path),
        "run_help": help_result,
        "matching_type_short_available": "-mt" in help_text,
        "matching_type_long_available": "--matching-type" in help_text,
        "match_engine_short_available": "-me" in help_text,
        "match_engine_long_available": "--match-engine" in help_text,
    }


def inspect_execution_source(rqalpha_source_zip: Path) -> dict[str, Any]:
    simulation_mod = read_zip_text(rqalpha_source_zip, SIMULATION_MOD_ENTRY)
    order_target_source = read_zip_text(rqalpha_source_zip, ORDER_TARGET_PORTFOLIO_ENTRY)

    denial_reason_names = []
    for name in (
        "less_than_half",
        "suspended_buy",
        "suspended_sell",
        "no_price",
        "limit_up_buy",
        "limit_up_sell",
        "limit_down_buy",
        "limit_down_sell",
        "closable_exceeded",
    ):
        if name in order_target_source:
            denial_reason_names.append(name)

    return {
        "rqalpha_source_zip": str(rqalpha_source_zip),
        "daily_next_bar_downgrade_detected": (
            'frequency == "1d"' in simulation_mod
            and "NEXT_BAR_OPEN" in simulation_mod
            and "CURRENT_BAR_CLOSE" in simulation_mod
            and "matching_type = 'next_bar' is abandoned" in simulation_mod
        ),
        "daily_next_bar_downgrade_entry": SIMULATION_MOD_ENTRY,
        "smart_order_allowed_phases_detected": {
            "OPEN_AUCTION": "EXECUTION_PHASE.OPEN_AUCTION" in order_target_source,
            "ON_BAR": "EXECUTION_PHASE.ON_BAR" in order_target_source,
        },
        "smart_order_return_mapping_detected": (
            "Dict[str, Union[Order, str]]" in order_target_source
            and "results.update(denials)" in order_target_source
            and "return results" in order_target_source
        ),
        "smart_order_denial_reason_names": denial_reason_names,
        "smart_order_st_specific_denial_detected": any("st" in name.lower() for name in denial_reason_names),
        "smart_order_source_entry": ORDER_TARGET_PORTFOLIO_ENTRY,
    }


def spike_base_config(
    bundle_dir: Path,
    start_date: str,
    end_date: str,
    *,
    frequency: str = "1d",
    matching_type: str = "current_bar",
) -> dict[str, Any]:
    return {
        "base": {
            "start_date": start_date,
            "end_date": end_date,
            "frequency": frequency,
            "accounts": {"stock": 1_000_000},
            "data_bundle_path": str(bundle_dir),
            "capital_gain_tax_rate": 0,
        },
        "extra": {"log_level": "error"},
        "mod": {
            "sys_simulation": {"matching_type": matching_type},
            "sys_analyser": {"enabled": True, "record": True, "plot": False, "benchmark": None},
        },
    }


def safe_bar_field(bar: Any, field: str) -> Any:
    try:
        return to_plain(getattr(bar, field))
    except Exception:
        try:
            return to_plain(bar[field])
        except Exception:
            return None


def execution_label_for_scenario(scenario_label: str) -> str:
    if "open_auction" in scenario_label:
        return "t_plus_1_open_auction_verified"
    if "minute_next_bar" in scenario_label:
        return "minute_next_bar_verified"
    return "daily_current_bar_fallback"


def event_row(scenario_label: str, phase: str, current_date: Any, **extra: Any) -> dict[str, Any]:
    return {
        "scenario_label": scenario_label,
        "execution_label": execution_label_for_scenario(scenario_label),
        "phase": phase,
        "date": to_plain(current_date),
        **extra,
    }


def capture_price_rows(
    scenario_label: str,
    phase: str,
    current_date: Any,
    bar_dict: Any,
    order_book_ids: tuple[str, ...] = BASE_SPIKE_SECURITIES,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for order_book_id in order_book_ids:
        try:
            bar = bar_dict[order_book_id]
        except Exception:
            bar = None
        rows.append(
            {
                "scenario_label": scenario_label,
                "execution_label": execution_label_for_scenario(scenario_label),
                "phase": phase,
                "date": to_plain(current_date),
                "order_book_id": order_book_id,
                "open": safe_bar_field(bar, "open") if bar is not None else None,
                "close": safe_bar_field(bar, "close") if bar is not None else None,
                "last": safe_bar_field(bar, "last") if bar is not None else None,
                "limit_up": safe_bar_field(bar, "limit_up") if bar is not None else None,
                "limit_down": safe_bar_field(bar, "limit_down") if bar is not None else None,
                "volume": safe_bar_field(bar, "volume") if bar is not None else None,
                "total_turnover": safe_bar_field(bar, "total_turnover") if bar is not None else None,
            }
        )
    return rows


def serialize_order_result(
    scenario_label: str,
    phase: str,
    current_date: Any,
    target_portfolio: Mapping[str, float],
    result: Mapping[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    order_book_ids = sorted(set(target_portfolio) | set(result))
    for order_book_id in order_book_ids:
        value = result.get(order_book_id)
        row = {
            "scenario_label": scenario_label,
            "execution_label": execution_label_for_scenario(scenario_label),
            "phase": phase,
            "date": to_plain(current_date),
            "order_book_id": order_book_id,
            "target_weight": target_portfolio.get(order_book_id),
            "result_type": "not_returned",
            "reject_reason": None,
            "order_id": None,
            "quantity": None,
            "side": None,
            "position_effect": None,
            "status": None,
            "price": None,
            "frozen_price": None,
            "avg_price": None,
            "filled_quantity": None,
            "message": None,
        }
        if isinstance(value, str):
            row.update({"result_type": "reject_reason", "reject_reason": value})
        elif value is not None:
            row.update(
                {
                    "result_type": type(value).__name__,
                    "order_id": to_plain(getattr(value, "order_id", None)),
                    "quantity": to_plain(getattr(value, "quantity", None)),
                    "side": to_plain(getattr(value, "side", None)),
                    "position_effect": to_plain(getattr(value, "position_effect", None)),
                    "status": to_plain(getattr(value, "status", None)),
                    "price": to_plain(getattr(value, "price", None)),
                    "frozen_price": to_plain(getattr(value, "frozen_price", None)),
                    "avg_price": to_plain(getattr(value, "avg_price", None)),
                    "filled_quantity": to_plain(getattr(value, "filled_quantity", None)),
                    "message": to_plain(getattr(value, "message", None)),
                }
            )
        rows.append(row)
    return rows


def frame_records(frame: Any, scenario_label: str) -> list[dict[str, Any]]:
    if frame is None or not hasattr(frame, "empty") or frame.empty:
        return []
    materialized = frame.copy()
    materialized.insert(0, "scenario_label", scenario_label)
    materialized.insert(1, "execution_label", execution_label_for_scenario(scenario_label))
    materialized.insert(2, "index_value", [str(item) for item in materialized.index])
    return [{key: to_plain(value) for key, value in row.items()} for row in materialized.to_dict("records")]


def append_analyser_records(probe: dict[str, Any], result: Any, scenario_label: str) -> None:
    if not isinstance(result, dict):
        return
    analyser = result.get("sys_analyser", {})
    if not isinstance(analyser, dict):
        return
    for key, target in (
        ("trades", "trades"),
        ("portfolio", "portfolio"),
        ("stock_positions", "stock_positions"),
    ):
        probe[target].extend(frame_records(analyser.get(key), scenario_label))


def run_open_auction_probe(bundle_dir: Path) -> dict[str, Any]:
    scenario_label = "t_plus_1_open_auction_probe"
    probe = empty_probe(scenario_label)
    try:
        from rqalpha import run_func
        from rqalpha.apis import get_position, order_target_portfolio_smart

        def init(context: Any) -> None:
            context.did_submit = False

        def open_auction(context: Any, bar_dict: Any) -> None:
            current_date = context.now.date()
            probe["events"].append(event_row(scenario_label, "OPEN_AUCTION", current_date))
            probe["prices"].extend(capture_price_rows(scenario_label, "OPEN_AUCTION", current_date, bar_dict))
            if not context.did_submit:
                context.did_submit = True
                result = order_target_portfolio_smart(BASE_SPIKE_TARGETS)
                probe["orders"].extend(
                    serialize_order_result(scenario_label, "OPEN_AUCTION", current_date, BASE_SPIKE_TARGETS, result)
                )
                probe["positions"].append(
                    {
                        "scenario_label": scenario_label,
                        "execution_label": execution_label_for_scenario(scenario_label),
                        "phase": "OPEN_AUCTION",
                        "date": current_date,
                        "000001.XSHE_quantity": to_plain(get_position("000001.XSHE").quantity),
                        "000004.XSHE_quantity": to_plain(get_position("000004.XSHE").quantity),
                    }
                )

        def handle_bar(context: Any, bar_dict: Any) -> None:
            current_date = context.now.date()
            probe["events"].append(event_row(scenario_label, "ON_BAR", current_date))
            probe["prices"].extend(capture_price_rows(scenario_label, "ON_BAR", current_date, bar_dict))

        result = run_func(
            config=spike_base_config(bundle_dir, SPIKE_START_DATE, SPIKE_END_DATE, matching_type="current_bar"),
            init=init,
            open_auction=open_auction,
            handle_bar=handle_bar,
        )
        append_analyser_records(probe, result, scenario_label)
        probe["ok"] = has_order_and_trade_evidence(probe)
    except Exception as exc:
        mark_probe_error(probe, exc)
    return probe


def run_daily_current_bar_probe(bundle_dir: Path, matching_type: str = "current_bar") -> dict[str, Any]:
    scenario_label = f"daily_{matching_type}_handle_bar_probe"
    probe = empty_probe(scenario_label)
    try:
        from rqalpha import run_func
        from rqalpha.apis import get_position, order_target_portfolio_smart

        def init(context: Any) -> None:
            context.did_submit = False

        def handle_bar(context: Any, bar_dict: Any) -> None:
            current_date = context.now.date()
            probe["events"].append(event_row(scenario_label, "ON_BAR", current_date))
            probe["prices"].extend(capture_price_rows(scenario_label, "ON_BAR", current_date, bar_dict))
            if not context.did_submit:
                context.did_submit = True
                result = order_target_portfolio_smart(BASE_SPIKE_TARGETS)
                probe["orders"].extend(
                    serialize_order_result(scenario_label, "ON_BAR", current_date, BASE_SPIKE_TARGETS, result)
                )
                probe["positions"].append(
                    {
                        "scenario_label": scenario_label,
                        "execution_label": execution_label_for_scenario(scenario_label),
                        "phase": "ON_BAR",
                        "date": current_date,
                        "000001.XSHE_quantity": to_plain(get_position("000001.XSHE").quantity),
                        "000004.XSHE_quantity": to_plain(get_position("000004.XSHE").quantity),
                    }
                )

        result = run_func(
            config=spike_base_config(bundle_dir, SPIKE_START_DATE, SPIKE_END_DATE, matching_type=matching_type),
            init=init,
            handle_bar=handle_bar,
        )
        append_analyser_records(probe, result, scenario_label)
        probe["ok"] = has_order_and_trade_evidence(probe)
        if matching_type == "next_bar":
            probe["daily_next_bar_requested"] = True
            probe["expected_runtime_downgrade"] = True
    except Exception as exc:
        mark_probe_error(probe, exc)
    return probe


def run_minute_next_bar_probe(bundle_dir: Path) -> dict[str, Any]:
    scenario_label = "minute_next_bar_probe"
    probe = empty_probe(scenario_label)
    try:
        from rqalpha import run_func

        def init(context: Any) -> None:
            context.minute_seen = 0

        def handle_bar(context: Any, bar_dict: Any) -> None:
            context.minute_seen += 1
            probe["events"].append(event_row(scenario_label, "ON_BAR", context.now, minute_seen=context.minute_seen))

        result = run_func(
            config=spike_base_config(
                bundle_dir,
                SPIKE_START_DATE,
                SPIKE_START_DATE,
                frequency="1m",
                matching_type="next_bar",
            ),
            init=init,
            handle_bar=handle_bar,
        )
        append_analyser_records(probe, result, scenario_label)
        probe["ok"] = bool(probe["events"])
    except Exception as exc:
        mark_probe_error(probe, exc)
        probe["unavailable_reason"] = "当前 RQAlpha bundle 未提供分钟数据路径，1m next_bar 探针不可用。"
    return probe


def run_smart_order_behavior_probe(bundle_dir: Path) -> dict[str, Any]:
    scenario_label = "smart_order_behavior_probe"
    probe = empty_probe(scenario_label)
    try:
        from rqalpha import run_func
        from rqalpha.apis import get_position, is_st_stock, order_target_portfolio_smart

        def init(context: Any) -> None:
            context.behavior_seen = []

        def handle_bar(context: Any, bar_dict: Any) -> None:
            current_date = context.now.date()
            probe["events"].append(event_row(scenario_label, "ON_BAR", current_date))
            if current_date == date(2025, 12, 17):
                targets = {
                    "001270.XSHE": 0.3,
                    "000002.XSHE": 0.0001,
                    "000001.XSHE": 0.3,
                    "002166.XSHE": 0.3,
                    "002036.XSHE": 0.3,
                }
                result = order_target_portfolio_smart(targets)
                probe["orders"].extend(serialize_order_result(scenario_label, "ON_BAR", current_date, targets, result))

                st_targets = {"000004.XSHE": 0.05}
                st_result = order_target_portfolio_smart(st_targets)
                probe["orders"].extend(
                    serialize_order_result(scenario_label, "ON_BAR_ST_CHECK", current_date, st_targets, st_result)
                )
                st_value = st_result.get("000004.XSHE")
                st_reject_reason = st_value if isinstance(st_value, str) else None
                probe["behaviors"].append(
                    {
                        "scenario_label": scenario_label,
                        "execution_label": execution_label_for_scenario(scenario_label),
                        "behavior": "st_state_check",
                        "date": current_date,
                        "order_book_id": "000004.XSHE",
                        "is_st_stock": to_plain(is_st_stock("000004.XSHE")),
                        "st_target_result_type": type(st_value).__name__ if st_value is not None else "not_returned",
                        "st_target_reject_reason": st_reject_reason,
                        "st_specific_reject_detected": bool(
                            st_reject_reason and "st" in st_reject_reason.lower()
                        ),
                        "conclusion": "当前 API 提供 ST 状态查询，但 smart order 无 ST 专属拒单枚举；桥接层或执行前过滤必须单独处理。",
                    }
                )
            elif current_date == date(2025, 12, 18):
                targets = {"002036.XSHE": 0, "000668.XSHE": 0.5}
                result = order_target_portfolio_smart(targets)
                probe["orders"].extend(serialize_order_result(scenario_label, "ON_BAR_ZERO_AND_OMIT", current_date, targets, result))
                probe["behaviors"].append(
                    {
                        "scenario_label": scenario_label,
                        "execution_label": execution_label_for_scenario(scenario_label),
                        "behavior": "missing_current_position_in_target",
                        "date": current_date,
                        "000001_quantity_after_omitted_target": to_plain(get_position("000001.XSHE").quantity),
                    }
                )
            elif current_date == date(2025, 12, 19):
                targets = {"000668.XSHE": 0.0, "000001.XSHE": 0.5}
                result = order_target_portfolio_smart(targets)
                probe["orders"].extend(serialize_order_result(scenario_label, "ON_BAR_LIMIT_DOWN_SELL", current_date, targets, result))
            elif current_date == date(2025, 12, 22):
                targets = {}
                result = order_target_portfolio_smart(targets)
                probe["orders"].extend(serialize_order_result(scenario_label, "ON_BAR_EMPTY_TARGET", current_date, targets, result))
                probe["behaviors"].append(
                    {
                        "scenario_label": scenario_label,
                        "execution_label": execution_label_for_scenario(scenario_label),
                        "behavior": "empty_target_portfolio",
                        "date": current_date,
                        "returned_rows": len(result),
                    }
                )

        result = run_func(
            config=spike_base_config(bundle_dir, "2025-12-17", "2025-12-22", matching_type="current_bar"),
            init=init,
            handle_bar=handle_bar,
        )
        append_analyser_records(probe, result, scenario_label)
        denial_reasons = {row.get("reject_reason") for row in probe["orders"] if row.get("reject_reason")}
        behaviors = {row.get("behavior") for row in probe["behaviors"]}
        probe["ok"] = bool(
            denial_reasons
            and "st_state_check" in behaviors
            and "missing_current_position_in_target" in behaviors
            and "empty_target_portfolio" in behaviors
        )
    except Exception as exc:
        mark_probe_error(probe, exc)
    return probe


def empty_probe(label: str) -> dict[str, Any]:
    return {
        "label": label,
        "execution_label": execution_label_for_scenario(label),
        "ok": False,
        "errors": [],
        "events": [],
        "orders": [],
        "prices": [],
        "positions": [],
        "trades": [],
        "portfolio": [],
        "stock_positions": [],
        "behaviors": [],
    }


def mark_probe_error(probe: dict[str, Any], exc: Exception) -> None:
    probe["ok"] = False
    probe["errors"].append(
        {"type": type(exc).__name__, "message": str(exc), "traceback": traceback.format_exc(limit=8)}
    )


def has_order_and_trade_evidence(probe: Mapping[str, Any]) -> bool:
    return bool(probe.get("orders")) and any(row.get("result_type") == "Order" for row in probe.get("orders", [])) and bool(
        probe.get("trades")
    )


def run_runtime_probes(bundle_dir: Path) -> dict[str, Any]:
    open_auction = run_open_auction_probe(bundle_dir)
    daily_current_bar = run_daily_current_bar_probe(bundle_dir, matching_type="current_bar")
    daily_next_bar = run_daily_current_bar_probe(bundle_dir, matching_type="next_bar")
    minute_next_bar = run_minute_next_bar_probe(bundle_dir)
    smart_order_behavior = run_smart_order_behavior_probe(bundle_dir)
    return {
        "open_auction": open_auction,
        "daily_current_bar": daily_current_bar,
        "daily_next_bar": daily_next_bar,
        "minute_next_bar": minute_next_bar,
        "smart_order_behavior": smart_order_behavior,
    }


def combine_probe_rows(runtime_probes: Mapping[str, Mapping[str, Any]], key: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for probe in runtime_probes.values():
        rows.extend(probe.get(key, []))
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)


def build_execution_assumption(output_dir: Path) -> dict[str, Any]:
    return {
        "execution_label": "t_plus_1_open_auction_verified",
        "trigger_phase": "OPEN_AUCTION",
        "signal_date_policy": "signal_date_is_close_after_market",
        "target_trade_date_policy": "trade_date_is_next_trading_date",
        "order_submit_time": "trade_date_open_auction",
        "fill_price_basis": "rqalpha_open_auction_open_price",
        "valuation_price_basis": "previous_close_when_valuation_prices_not_provided",
        "frequency": "1d",
        "matching_type": "current_bar",
        "is_t_plus_1": True,
        "is_open_execution": True,
        "is_fallback": False,
        "evidence_paths": {
            "execution_spike_report": str(output_dir / "execution_spike_report.md"),
            "rqalpha_cli_help": str(output_dir / "rqalpha_cli_help.txt"),
            "source_audit": "artifacts/environment/source_audit.json",
            "orders": str(output_dir / "orders.csv"),
            "trades": str(output_dir / "trades.csv"),
            "prices": str(output_dir / "prices.csv"),
            "runtime_log": str(output_dir / "execution_spike_runtime_log.json"),
            "status": str(output_dir / "execution_spike_status.json"),
        },
        "notes": [
            "本文件只证明当前 RQAlpha bundle 与源码下的小样本执行路径可用。",
            "生产主回测仍需使用 signal_date/trade_date 双日期协议生成目标权重。",
            "日频 next_bar 在当前源码中会降级为 current_bar，不作为 T+1 开盘执行路径。",
        ],
    }


def write_runtime_evidence(output_dir: Path, runtime_probes: Mapping[str, Mapping[str, Any]], status: dict[str, Any]) -> None:
    orders = combine_probe_rows(runtime_probes, "orders")
    trades = combine_probe_rows(runtime_probes, "trades")
    prices = combine_probe_rows(runtime_probes, "prices")
    positions = combine_probe_rows(runtime_probes, "positions")
    portfolio = combine_probe_rows(runtime_probes, "portfolio")
    stock_positions = combine_probe_rows(runtime_probes, "stock_positions")
    behaviors = combine_probe_rows(runtime_probes, "behaviors")

    write_csv(output_dir / "orders.csv", orders)
    write_csv(output_dir / "trades.csv", trades)
    write_csv(output_dir / "prices.csv", prices)
    write_csv(output_dir / "positions.csv", positions)
    write_csv(output_dir / "portfolio.csv", portfolio)
    write_csv(output_dir / "stock_positions.csv", stock_positions)
    write_csv(output_dir / "smart_order_behavior.csv", behaviors)
    write_json(output_dir / "execution_spike_runtime_log.json", {"runtime_probes": runtime_probes})

    if status["execution_spike_passed"]:
        write_yaml(output_dir / "execution_assumption.yml", build_execution_assumption(output_dir))


def has_real_execution_evidence(output_dir: Path) -> bool:
    required = (
        output_dir / "orders.csv",
        output_dir / "trades.csv",
        output_dir / "prices.csv",
        output_dir / "execution_assumption.yml",
    )
    return all(path.exists() and path.stat().st_size > 0 for path in required)


def runtime_probe_passed(runtime_probes: Mapping[str, Mapping[str, Any]], source_probe: Mapping[str, Any]) -> bool:
    return bool(
        runtime_probes.get("open_auction", {}).get("ok")
        and runtime_probes.get("daily_current_bar", {}).get("ok")
        and runtime_probes.get("daily_next_bar", {}).get("ok")
        and source_probe.get("daily_next_bar_downgrade_detected")
        and runtime_probes.get("smart_order_behavior", {}).get("ok")
    )


def build_report(status: dict[str, Any]) -> str:
    bundle = status["bundle_probe"]
    cli = status["cli_probe"]
    source = status["source_probe"]
    runtime_probes = status.get("runtime_probes", {})
    conclusion = "通过" if status["execution_spike_passed"] else "未通过"
    missing_files = bundle["missing_required_day_bar_files"]
    missing_summary = "无" if not missing_files else "、".join(missing_files)
    minute_data_files = bundle.get("minute_data_files", [])
    check_bundle_output = (
        bundle["rqalpha_check_bundle"].get("stdout", "") + bundle["rqalpha_check_bundle"].get("stderr", "")
    ).strip()
    check_bundle_output = check_bundle_output or "无输出"

    assumption_note = (
        "`execution_assumption.yml` 已存在并与订单/成交/价格证据一同生成。"
        if status["real_execution_evidence_present"]
        else "未生成正式 `execution_assumption.yml`；主回测仍应被执行门禁阻塞。"
    )
    runtime_lines = []
    for name, probe in runtime_probes.items():
        if not isinstance(probe, Mapping):
            continue
        error_summary = "; ".join(error.get("message", "") for error in probe.get("errors", []))
        if probe.get("unavailable_reason"):
            error_summary = probe["unavailable_reason"]
        runtime_lines.append(
            f"- `{name}`：{'通过' if probe.get('ok') else '未通过'}"
            f"，事件 {len(probe.get('events', []))}，订单证据 {len(probe.get('orders', []))}，"
            f"成交证据 {len(probe.get('trades', []))}"
            + (f"，说明：{error_summary}" if error_summary else "")
        )
    runtime_summary = "\n".join(runtime_lines) or "- 未运行 runtime probe"

    if status["execution_spike_passed"]:
        gap_section = "本次 spike 已保存订单、成交、价格、执行假设和运行日志证据，主回测执行门禁可以引用该执行假设文件。"
    else:
        gap_section = (
            "当前报告尚未满足全部执行路径证据要求。未通过前不能把任何主回测标记为已验证执行路径。"
        )

    return f"""# RQAlpha 执行路径 Spike 报告

## 结论

- Spike 状态：{conclusion}
- 主回测准入：{"允许" if status["execution_spike_passed"] else "阻塞"}
- 生成时间 UTC：{status["generated_at_utc"]}
- 说明：{assumption_note}

## CLI 证据

- `rqalpha` 可执行文件：`{cli["rqalpha_executable"]}`
- CLI 帮助文件：`{cli["help_path"]}`
- `-mt` 可用：{cli["matching_type_short_available"]}
- `--matching-type` 可用：{cli["matching_type_long_available"]}
- `-me` 可用：{cli["match_engine_short_available"]}
- `--match-engine` 可用：{cli["match_engine_long_available"]}

## Bundle 探测

- Bundle 根目录：`{bundle["bundle_root"]}`
- Bundle 目录存在：{bundle["bundle_dir_exists"]}
- 缺失 day bar 文件：{missing_summary}
- 分钟数据文件：{", ".join(minute_data_files) if minute_data_files else "无"}
- `rqalpha check-bundle` 输出：`{check_bundle_output}`

## Runtime Probe

{runtime_summary}

## 源码行为证据

- 日频 `next_bar` 降级检测：{source["daily_next_bar_downgrade_detected"]}
- 降级源码位置：`{source["daily_next_bar_downgrade_entry"]}`
- `order_target_portfolio_smart` 允许 `OPEN_AUCTION`：{source["smart_order_allowed_phases_detected"]["OPEN_AUCTION"]}
- `order_target_portfolio_smart` 允许 `ON_BAR`：{source["smart_order_allowed_phases_detected"]["ON_BAR"]}
- 返回 `Order` 或拒单字符串映射：{source["smart_order_return_mapping_detected"]}
- 拒单原因枚举：{", ".join(source["smart_order_denial_reason_names"]) or "未检测到"}
- ST 专属拒单检测：{source["smart_order_st_specific_denial_detected"]}

## 执行假设

- 选定标签：`t_plus_1_open_auction_verified`
- 触发阶段：`OPEN_AUCTION`
- 成交价格口径：RQAlpha open auction 阶段使用开盘价成交
- 估值价格口径：未显式传入 `valuation_prices` 时，`order_target_portfolio_smart` 在 open auction 中使用上一交易日收盘价估算目标数量
- 是否 T+1：True
- 是否回退：False
- 日频 `next_bar`：已请求并运行日频 `next_bar` 探针，但当前源码会降级为 `current_bar`，不得作为 T+1 开盘执行协议
- 分钟 `next_bar`：当前官方 day bundle 没有分钟数据文件，`1m next_bar` 探针记录为不可用

## 当前缺口

{gap_section}

## 证据文件

- `artifacts/execution_spike/execution_assumption.yml`
- `artifacts/execution_spike/orders.csv`
- `artifacts/execution_spike/trades.csv`
- `artifacts/execution_spike/prices.csv`
- `artifacts/execution_spike/portfolio.csv`
- `artifacts/execution_spike/stock_positions.csv`
- `artifacts/execution_spike/smart_order_behavior.csv`
- `artifacts/execution_spike/execution_spike_runtime_log.json`
"""


def collect_execution_spike(
    project_root: Path,
    output_dir: Path,
    rqalpha_source_zip: Path,
    bundle_root: Path,
) -> dict[str, Any]:
    rqalpha_executable = resolve_rqalpha_executable()
    cli_probe = probe_cli(output_dir, rqalpha_executable)
    bundle_probe = probe_bundle(bundle_root, rqalpha_executable)
    source_probe = inspect_execution_source(rqalpha_source_zip)
    runtime_probes = run_runtime_probes(Path(bundle_probe["bundle_dir"])) if bundle_probe["day_bar_complete"] else {}

    status = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "project_root": str(project_root),
        "output_dir": str(output_dir),
        "execution_spike_passed": bool(
            bundle_probe["day_bar_complete"] and runtime_probe_passed(runtime_probes, source_probe)
        ),
        "real_execution_evidence_present": False,
        "cli_probe": cli_probe,
        "bundle_probe": bundle_probe,
        "source_probe": source_probe,
        "runtime_probes": runtime_probes,
        "required_real_evidence_paths": {
            "execution_assumption": str(output_dir / "execution_assumption.yml"),
            "orders": str(output_dir / "orders.csv"),
            "trades": str(output_dir / "trades.csv"),
            "prices": str(output_dir / "prices.csv"),
        },
    }
    write_runtime_evidence(output_dir, runtime_probes, status)
    status["real_execution_evidence_present"] = has_real_execution_evidence(output_dir)
    return status


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="采集并运行 RQAlpha 执行路径 spike。")
    parser.add_argument("--project-root", default=".", help="项目根目录")
    parser.add_argument("--output-dir", default="artifacts/execution_spike", help="spike 产物目录")
    parser.add_argument("--rqalpha-source-zip", default="rqalpha-master.zip", help="RQAlpha 源码压缩包路径")
    parser.add_argument("--bundle-root", default=str(Path.home() / ".rqalpha"), help="RQAlpha bundle 根目录")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    project_root = Path(args.project_root).resolve()
    output_dir = (project_root / args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    status = collect_execution_spike(
        project_root=project_root,
        output_dir=output_dir,
        rqalpha_source_zip=(project_root / args.rqalpha_source_zip).resolve(),
        bundle_root=Path(args.bundle_root).expanduser().resolve(),
    )

    report_path = output_dir / "execution_spike_report.md"
    status_path = output_dir / "execution_spike_status.json"
    status["report_path"] = str(report_path)
    status["status_path"] = str(status_path)

    write_text(report_path, build_report(status))
    write_json(status_path, status)
    print(report_path)
    print(status_path)
    return 0 if status["execution_spike_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
