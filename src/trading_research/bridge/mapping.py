from __future__ import annotations

from trading_research.data_pipeline.instruments import InstrumentMapper


def map_qlib_code_to_rqalpha(code: str, mapper: InstrumentMapper) -> str:
    return mapper.to_rqalpha(code)
