"""Trade History page object wrapping generate_history.py and history_parser.py."""

from __future__ import annotations

from datetime import date

import generate_history as history_module
from utils.history_parser import TradeRecord, extract_table_from_page, find_trade


class TradeHistoryPage:
    def __init__(self, page) -> None:
        self.page = page

    def generate(
        self,
        model_name: str,
        unique_name: str,
        from_date: date,
        to_date: date,
    ) -> history_module.HistoryResult:
        return history_module.generate_history(
            self.page, model_name, unique_name, from_date, to_date
        )

    def read_visible_trades(self, *, max_pages: int = 100) -> list[TradeRecord]:
        return extract_table_from_page(self.page, max_pages=max_pages)

    def find_trade_record(
        self,
        records: list[TradeRecord],
        *,
        symbol: str,
        entry_time: str | None = None,
        strategy_tag: str | None = None,
        require_unique: bool = False,
    ) -> TradeRecord | None:
        return find_trade(
            records,
            symbol=symbol,
            entry_time=entry_time,
            strategy_tag=strategy_tag,
            require_unique=require_unique,
        )
