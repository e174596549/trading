from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable


class TradingCalendarError(ValueError):
    pass


def parse_trade_date(value: str | date | datetime) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value), "%Y-%m-%d").date()


@dataclass(frozen=True)
class TradingCalendar:
    dates: tuple[date, ...]

    @classmethod
    def from_dates(cls, dates: Iterable[str | date | datetime]) -> "TradingCalendar":
        normalized = tuple(sorted(set(parse_trade_date(value) for value in dates)))
        if not normalized:
            raise TradingCalendarError("trading_calendar_empty")
        return cls(dates=normalized)

    def contains(self, value: str | date | datetime) -> bool:
        return parse_trade_date(value) in self.dates

    def prev_trade_date(self, value: str | date | datetime) -> date:
        current = parse_trade_date(value)
        index = bisect_left(self.dates, current) - 1
        if index < 0:
            raise TradingCalendarError(f"prev_trade_date_not_found:{current.isoformat()}")
        return self.dates[index]

    def next_trade_date(self, signal_date: str | date | datetime) -> date:
        current = parse_trade_date(signal_date)
        if current not in self.dates:
            raise TradingCalendarError(f"signal_date_not_in_calendar:{current.isoformat()}")

        index = bisect_right(self.dates, current)
        if index >= len(self.dates):
            raise TradingCalendarError(f"next_trade_date_not_found:{current.isoformat()}")
        return self.dates[index]

    def align_signal_to_trade_date(self, signal_date: str | date | datetime) -> tuple[date, date]:
        normalized_signal_date = parse_trade_date(signal_date)
        trade_date = self.next_trade_date(normalized_signal_date)
        if trade_date <= normalized_signal_date:
            raise TradingCalendarError(f"trade_date_not_after_signal_date:{normalized_signal_date.isoformat()}")
        return normalized_signal_date, trade_date
