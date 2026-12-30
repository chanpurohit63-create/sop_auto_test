"""Cancelled trade validation tests against historical records and edge cases."""

import pytest

from utils.assertions import assert_validation_passed
from utils.history_parser import TradeRecord, parse_dicts
from utils.test_data import HISTORICAL_10_TRADES
from utils.trade_validator import compute_trade_summary, validate_cancelled_trade


pytestmark = pytest.mark.offline


def _cancelled_records():
    return [r for r in parse_dicts(HISTORICAL_10_TRADES) if r.is_cancelled]


@pytest.mark.parametrize("record", _cancelled_records(), ids=lambda r: f"cancelled_trade_{r.s_no}")
def test_historical_cancelled_trades_have_zero_prices_and_pnl(record, qa_meta):
    """Validate Trades 7, 9, and 10 have zero Entry/Exit/PnL and valid ExitReason."""
    validation = validate_cancelled_trade(record)
    assert_validation_passed(validation, f"Cancelled trade {record.s_no}")
    qa_meta(
        test_case_id=f"CXL-HIST-{record.s_no}",
        actual_result=f"Reason={record.exit_reason}",
    )


@pytest.mark.parametrize(
    "reason",
    [
        "1m Timeframe Expired Cancel at 50s",
        "Paper Discontinue Cancel (Trading Disabled)",
        "Script Discontinued Before Entry",
        "Invalid Signal Rejected",
        "Entry Not Executed",
        "Duplicate Signal Ignored",
        "Cancelled Before Entry",
    ],
)
def test_recognizes_standard_cancellation_reasons(reason):
    """Ensure all documented cancellation scenarios are classified as cancelled."""
    record = TradeRecord(
        s_no="99",
        symbol="BANKNIFTY23NOV26F",
        trade="BUY",
        entry_price="0",
        exit_price="0",
        pnl="0",
        exit_reason=reason,
        status="Cancelled",
    )
    assert record.is_cancelled is True
    assert validate_cancelled_trade(record).passed is True


def test_detects_artificial_entry_price_or_pnl_on_cancelled_trade():
    """Fail validation if a cancelled trade records non-zero Entry Price, Exit, or PnL."""
    bad_record = TradeRecord(
        s_no="11",
        symbol="BANKNIFTY23NOV26F",
        trade="BUY",
        entry_price="508",
        exit_price="0",
        pnl="-50",
        exit_reason="Paper Discontinue Cancel (Trading Disabled)",
        status="Cancelled",
    )
    result = validate_cancelled_trade(bad_record)
    assert result.passed is False
    assert "entry_price" in result.mismatches
    assert "pnl" in result.mismatches


def test_cancelled_trades_excluded_from_executed_counts():
    """Verify cancellation does not alter executed count or PnL of unrelated trades."""
    records = parse_dicts(HISTORICAL_10_TRADES)
    summary = compute_trade_summary(records)
    assert summary.total_trades == 10
    assert summary.executed_trades == 7
    assert summary.cancelled_trades == 3
