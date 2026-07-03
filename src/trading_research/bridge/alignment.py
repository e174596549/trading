from __future__ import annotations

from datetime import date

from trading_research.data_pipeline.calendar import TradingCalendar


def signal_date_to_trade_date(calendar: TradingCalendar, signal_date: str | date) -> tuple[date, date]:
    return calendar.align_signal_to_trade_date(signal_date)
