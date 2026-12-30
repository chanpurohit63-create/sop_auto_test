"""Decimal PnL calculation tests using the 7 executed historical baseline trades."""

from decimal import Decimal

import pytest

from utils.assertions import assert_validation_passed
from utils.history_parser import parse_dicts
from utils.test_data import HISTORICAL_10_TRADES
from utils.trade_calculator import calculate_pnl, resolve_executed_quantity
from utils.trade_validator import validate_trade_pnl


pytestmark = pytest.mark.offline


def _executed_records():
    return [r for r in parse_dicts(HISTORICAL_10_TRADES) if not r.is_cancelled]


@pytest.mark.parametrize("record", _executed_records(), ids=lambda r: f"trade_{r.s_no}")
def test_historical_executed_trade_pnl_matches_decimal_math(record, qa_meta):
    """Validate BUY PnL = (Exit - Entry) * Qty across all 7 executed baseline trades."""
    validation = validate_trade_pnl(record)
    assert_validation_passed(validation, f"Trade {record.s_no}")
    qa_meta(
        test_case_id=f"PNL-HIST-{record.s_no}",
        actual_result=validation.summary,
    )


def test_sell_pnl_formula():
    """Validate SELL PnL = (Entry - Exit) * Quantity."""
    assert calculate_pnl("510.50", "505.25", "30", "SELL") == Decimal("157.50")
    assert calculate_pnl("510.50", "513.00", "30", "SELL") == Decimal("-75.00")


def test_lot_size_not_blindly_assumed_equal_to_quantity():
    """Refuse to assume Lot Size equals executed Quantity without lot_multiplier."""
    ambiguous = resolve_executed_quantity({"Lot Size": "2"})
    assert ambiguous.quantity is None
    assert ambiguous.ambiguous is True
    assert "refusing to assume" in ambiguous.note.casefold()

    resolved = resolve_executed_quantity({"Lot Size": "2"}, lot_multiplier="30")
    assert resolved.quantity == Decimal("60")
    assert resolved.ambiguous is False

    explicit = resolve_executed_quantity({"Lot Size": "1", "Quantity": "30"})
    assert explicit.quantity == Decimal("30")
    assert explicit.source == "Quantity"


def test_negative_quantity_rejected():
    """Ensure negative executed quantity raises ValueError."""
    with pytest.raises(ValueError, match="negative"):
        calculate_pnl("500", "510", "-30", "BUY")
