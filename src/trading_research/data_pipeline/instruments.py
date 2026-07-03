from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import re
from typing import Any, Iterable, Mapping


EXCHANGE_TO_RQALPHA = {
    "SH": "XSHG",
    "SSE": "XSHG",
    "XSHG": "XSHG",
    "SZ": "XSHE",
    "SZSE": "XSHE",
    "XSHE": "XSHE",
}

RQALPHA_TO_SHORT_EXCHANGE = {
    "XSHG": "SH",
    "XSHE": "SZ",
}

REQUIRED_DIM_INSTRUMENT_FIELDS = {
    "instrument_id",
    "qlib_code",
    "rqalpha_code",
    "exchange",
    "list_date",
    "is_active",
}


class InstrumentMappingError(ValueError):
    pass


@dataclass(frozen=True)
class DimInstrumentIssue:
    field: str
    code: str
    reason: str


@dataclass(frozen=True)
class InstrumentRecord:
    instrument_id: str
    qlib_code: str
    rqalpha_code: str
    exchange: str
    list_date: date
    is_active: bool

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> "InstrumentRecord":
        missing = sorted(field for field in REQUIRED_DIM_INSTRUMENT_FIELDS if row.get(field) in (None, ""))
        if missing:
            raise InstrumentMappingError(f"dim_instrument_missing_fields:{','.join(missing)}")

        exchange = normalize_exchange(row["exchange"])
        rqalpha_code = normalize_rqalpha_code(str(row["rqalpha_code"]))
        qlib_code = normalize_qlib_code(str(row["qlib_code"]))
        expected_rqalpha_code = qlib_to_rqalpha_code(qlib_code)
        if rqalpha_code != expected_rqalpha_code:
            raise InstrumentMappingError(f"dim_instrument_code_mismatch:{qlib_code}->{rqalpha_code}")

        return cls(
            instrument_id=str(row["instrument_id"]),
            qlib_code=qlib_code,
            rqalpha_code=rqalpha_code,
            exchange=exchange,
            list_date=parse_list_date(row["list_date"]),
            is_active=bool(row["is_active"]),
        )


def parse_list_date(value: str | date | datetime) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value), "%Y-%m-%d").date()


def normalize_exchange(exchange: str) -> str:
    normalized = exchange.strip().upper()
    if normalized not in EXCHANGE_TO_RQALPHA:
        raise InstrumentMappingError(f"unsupported_exchange:{exchange}")
    return EXCHANGE_TO_RQALPHA[normalized]


def normalize_rqalpha_code(code: str) -> str:
    normalized = code.strip().upper()
    match = re.fullmatch(r"(\d{6})\.(XSHG|XSHE)", normalized)
    if not match:
        raise InstrumentMappingError(f"invalid_rqalpha_code:{code}")
    return normalized


def normalize_qlib_code(code: str) -> str:
    normalized = code.strip().upper()

    match = re.fullmatch(r"(SH|SZ)(\d{6})", normalized)
    if match:
        exchange, digits = match.groups()
        return f"{exchange}{digits}"

    match = re.fullmatch(r"(\d{6})\.(SH|SZ|XSHG|XSHE)", normalized)
    if match:
        digits, exchange = match.groups()
        short_exchange = RQALPHA_TO_SHORT_EXCHANGE.get(exchange, exchange)
        return f"{short_exchange}{digits}"

    raise InstrumentMappingError(f"invalid_qlib_code:{code}")


def qlib_to_rqalpha_code(code: str) -> str:
    normalized = normalize_qlib_code(code)
    exchange = normalized[:2]
    digits = normalized[2:]
    rqalpha_exchange = EXCHANGE_TO_RQALPHA[exchange]
    return f"{digits}.{rqalpha_exchange}"


def validate_dim_instrument(rows: Iterable[Mapping[str, Any]]) -> list[DimInstrumentIssue]:
    issues: list[DimInstrumentIssue] = []
    active_instrument_ids: set[str] = set()
    active_qlib_codes: set[str] = set()
    active_rqalpha_codes: set[str] = set()

    for index, row in enumerate(rows):
        row_code = str(row.get("instrument_id") or row.get("qlib_code") or f"row_{index}")
        missing = sorted(field for field in REQUIRED_DIM_INSTRUMENT_FIELDS if row.get(field) in (None, ""))
        for field in missing:
            issues.append(DimInstrumentIssue(field=field, code=row_code, reason="missing_required_field"))
        if missing:
            continue

        try:
            record = InstrumentRecord.from_mapping(row)
        except (InstrumentMappingError, ValueError) as exc:
            issues.append(DimInstrumentIssue(field="dim_instrument", code=row_code, reason=str(exc)))
            continue

        if not record.is_active:
            continue

        if record.instrument_id in active_instrument_ids:
            issues.append(
                DimInstrumentIssue(field="instrument_id", code=record.instrument_id, reason="duplicate_active_value")
            )
        if record.qlib_code in active_qlib_codes:
            issues.append(DimInstrumentIssue(field="qlib_code", code=record.qlib_code, reason="duplicate_active_value"))
        if record.rqalpha_code in active_rqalpha_codes:
            issues.append(
                DimInstrumentIssue(field="rqalpha_code", code=record.rqalpha_code, reason="duplicate_active_value")
            )

        active_instrument_ids.add(record.instrument_id)
        active_qlib_codes.add(record.qlib_code)
        active_rqalpha_codes.add(record.rqalpha_code)

    return issues


@dataclass(frozen=True)
class InstrumentMapper:
    qlib_to_rqalpha: Mapping[str, str]

    @classmethod
    def from_dim_instrument(cls, rows: Iterable[Mapping[str, Any]]) -> "InstrumentMapper":
        issues = validate_dim_instrument(rows)
        if issues:
            reasons = ";".join(f"{issue.code}:{issue.reason}" for issue in issues)
            raise InstrumentMappingError(f"dim_instrument_invalid:{reasons}")

        mapping: dict[str, str] = {}
        for row in rows:
            if not bool(row["is_active"]):
                continue
            record = InstrumentRecord.from_mapping(row)
            mapping[record.qlib_code] = record.rqalpha_code
            mapping[f"{record.qlib_code[2:]}.{record.qlib_code[:2]}"] = record.rqalpha_code
            mapping[record.rqalpha_code] = record.rqalpha_code

        return cls(qlib_to_rqalpha=mapping)

    def to_rqalpha(self, code: str) -> str:
        if re.fullmatch(r"\d{6}\.(XSHG|XSHE)", code.strip().upper()):
            normalized = normalize_rqalpha_code(code)
        else:
            normalized = normalize_qlib_code(code)

        try:
            return self.qlib_to_rqalpha[normalized]
        except KeyError as exc:
            raise InstrumentMappingError(f"unmapped_instrument:{code}") from exc
