"""Trade History parser, header-order independence, pagination, and identity matching tests."""

from unittest.mock import MagicMock

import pytest

from pages.trade_history_page import TradeHistoryPage
from utils.history_parser import (
    CANONICAL_HISTORY_HEADERS,
    extract_table_from_page,
    find_trade,
    parse_csv_text,
    parse_dicts,
    parse_table_rows,
)
from utils.test_data import HISTORICAL_10_TRADES


def test_parse_table_rows_independent_of_column_order():
    """Verify parser maps all fields accurately even when columns are reordered."""
    reordered_headers = ["PnL", "ExitReason", "Symbol", "Entry Price", "Exit Price", "Entry Time", "Trade", "GroupN"]
    rows = [
        ["+90", "Target", "BANKNIFTY23NOV26F", "Entry Price: 508", "511", "09:16:00", "BUY", "STG_1"],
        ["", "", "", "", "", "", "", ""],
        ["Total PnL: +90", "", "", "", "", "", "", ""],
    ]
    parsed = parse_table_rows(reordered_headers, rows)
    assert len(parsed) == 1
    assert parsed[0].symbol == "BANKNIFTY23NOV26F"
    assert parsed[0].entry_price == "508"
    assert parsed[0].pnl == "+90"
    assert parsed[0].strategy_tag == "STG_1"


def test_canonical_headers_cover_all_15_required_columns():
    """Confirm canonical schema tracks all 15 SOPTools Trade History columns."""
    assert len(CANONICAL_HISTORY_HEADERS) == 15
    assert "ExitReason" in CANONICAL_HISTORY_HEADERS
    assert "MainSymbol" in CANONICAL_HISTORY_HEADERS
    assert "TradeExecution" in CANONICAL_HISTORY_HEADERS


def test_parse_csv_text_with_utf8_bom():
    """Verify CSV text parsing handles UTF-8 BOM and header aliases."""
    csv_text = "\ufeffSymbol,EntryTime,EntryPrice,ExitPrice,P&L,Trade,GroupN\nNIFTY,09:20:00,100,110,300,BUY,TAG1\n"
    records = parse_csv_text(csv_text)
    assert len(records) == 1
    assert records[0].entry_time == "09:20:00"
    assert records[0].pnl == "300"
    assert records[0].strategy_tag == "TAG1"


def test_find_trade_uses_symbol_entry_time_and_strategy_tag():
    """Verify trades are matched by identity instead of hardcoded row index."""
    records = list(reversed(parse_dicts(HISTORICAL_10_TRADES)))
    matched = find_trade(
        records,
        symbol="banknifty23nov26f",
        entry_time="09:40:00",
        strategy_tag="BANKNIFTY23NOV26F",
        require_unique=True,
    )
    assert matched is not None
    assert matched.s_no == "6"
    assert matched.pnl == "+88.50"

    assert find_trade(records, symbol="UNKNOWN", entry_time="09:40:00") is None


def test_extract_table_from_paginated_mock_page():
    """Verify extract_table_from_page traverses pagination dynamically."""
    headers = ["Symbol", "Entry Price", "Exit Price", "PnL"]
    page1_row = MagicMock()
    page1_row.locator.return_value.all_text_contents.return_value = ["NIFTY", "100", "110", "300"]
    page2_row = MagicMock()
    page2_row.locator.return_value.all_text_contents.return_value = ["BANKNIFTY", "200", "190", "-150"]

    def make_table(row):
        table = MagicMock()
        table.locator.side_effect = lambda sel: (
            MagicMock(all_inner_texts=MagicMock(return_value=headers))
            if sel == "thead th"
            else MagicMock(all=MagicMock(return_value=[row]))
        )
        return table

    table1, table2 = make_table(page1_row), make_table(page2_row)
    next_btn = MagicMock()
    next_btn.count.return_value = 1
    next_btn.is_disabled.side_effect = [False, True]

    page = MagicMock()
    table_calls = {"i": 0}

    def page_locator(sel):
        table_calls["i"] += 1
        current = table1 if table_calls["i"] == 1 else table2
        return MagicMock(all=MagicMock(return_value=[current]))

    page.locator.side_effect = page_locator
    page.get_by_role.return_value = next_btn

    records = extract_table_from_page(page)
    assert len(records) == 2
    assert {r.symbol for r in records} == {"NIFTY", "BANKNIFTY"}


def test_trade_history_page_wraps_find_trade():
    """Verify TradeHistoryPage reuses identity matching helper."""
    pom = TradeHistoryPage(MagicMock())
    records = parse_dicts(HISTORICAL_10_TRADES)
    found = pom.find_trade_record(records, symbol="BANKNIFTY23NOV26F", entry_time="09:50:00")
    assert found is not None and found.s_no == "8"


@pytest.mark.live
def test_live_trade_history_read_and_validate():
    """Live Trade History UI capture and validation (disabled until approved)."""
    pytest.fail("Live test placeholder; implement in Phase 5 after approval.")
