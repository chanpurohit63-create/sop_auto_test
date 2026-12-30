"""Target and Stoploss Decimal calculation engine tests."""

from decimal import Decimal

import pytest

from utils.history_parser import parse_dicts
from utils.test_data import HISTORICAL_10_TRADES, TARGET_SL_EXAMPLES
from utils.trade_calculator import (
    calculate_stoploss,
    calculate_target,
    calculate_target_and_stoploss,
)
from utils.trade_validator import validate_trade_target_sl


pytestmark = pytest.mark.offline


@pytest.mark.parametrize("example", TARGET_SL_EXAMPLES, ids=lambda item: str(item["name"]))
def test_prompt_target_sl_examples(example, qa_meta):
    """Verify prompt BUY Example 1 and SELL Example 2 (negative target flagged)."""
    result = calculate_target_and_stoploss(
        example["entry_price"],
        example["target"],
        example["stoploss"],
        str(example["trade_side"]),
        "Point",
        is_option=True,
    )
    assert result.target.calculated_price == example["expected_target"]
    assert result.stoploss.calculated_price == example["expected_sl"]
    assert result.target.is_valid_option_premium is example["expected_target_valid"]
    # Verify configured target was NOT silently modified.
    assert result.target.configured_value == example["target"]
    if not example["expected_target_valid"]:
        assert result.target.is_negative is True
        assert "negative" in result.target.warning.casefold()
    qa_meta(
        test_case_id=f"TSL-{example['name']}",
        actual_result=(
            f"Target={result.target.calculated_price}, SL={result.stoploss.calculated_price}, "
            f"valid_option={result.target.is_valid_option_premium}"
        ),
    )


def test_buy_and_sell_percentage_calculations():
    """Verify Percentage target and stoploss math for BUY and SELL trades."""
    buy_res = calculate_target_and_stoploss("200", "10", "5", "BUY", "Percentage")
    assert buy_res.target.calculated_price == Decimal("220")
    assert buy_res.stoploss.calculated_price == Decimal("190")

    sell_res = calculate_target_and_stoploss("200", "10", "5", "SELL", "Percentage")
    assert sell_res.target.calculated_price == Decimal("180")
    assert sell_res.stoploss.calculated_price == Decimal("210")


def test_decimal_precision_no_float_drift():
    """Ensure Decimal arithmetic avoids binary float artifacts (e.g. 502.85 + 1.15)."""
    res = calculate_target_and_stoploss("502.85", "1.15", "0.35", "BUY", "Point")
    assert res.target.calculated_price == Decimal("504.00")
    assert res.stoploss.calculated_price == Decimal("502.50")


def test_zero_target_and_zero_stoploss_produce_warnings():
    """Verify zero Target and zero SL compute entry price and emit warnings."""
    target = calculate_target("508", "0", "BUY", "Point")
    sl = calculate_stoploss("508", "0", "BUY", "Point")
    assert target.calculated_price == Decimal("508")
    assert sl.calculated_price == Decimal("508")
    assert "zero" in target.warning.casefold()
    assert "zero" in sl.warning.casefold()


def test_negative_configured_target_and_invalid_inputs():
    """Flag negative configured target and reject invalid side/mode/non-numeric inputs."""
    neg = calculate_target("100", "-10", "BUY", "Point")
    assert "negative" in neg.warning.casefold()
    assert neg.configured_value == Decimal("-10")

    with pytest.raises(ValueError):
        calculate_target("100", "10", "HOLD", "Point")
    with pytest.raises(ValueError):
        calculate_target("100", "10", "BUY", "Rupees")
    with pytest.raises(ValueError):
        calculate_target("abc", "10", "BUY", "Point")


def test_all_seven_executed_historical_trades_match_1_point_target_sl():
    """Verify all 7 executed historical BUY trades match Entry + 1 Target and Entry - 1 SL."""
    records = parse_dicts(HISTORICAL_10_TRADES)
    executed = [r for r in records if not r.is_cancelled]
    assert len(executed) == 7
    for record in executed:
        validation = validate_trade_target_sl(record, "1", "1", measurement_type="Point")
        assert validation.passed, f"Trade {record.s_no} failed: {validation.mismatches}"
