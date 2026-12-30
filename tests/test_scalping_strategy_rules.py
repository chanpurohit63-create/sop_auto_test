"""Offline tests for all 5 SOPTools Scalping strategy rules + bug-injection checks."""

from decimal import Decimal

import pytest

from utils.history_parser import parse_dicts
from utils.scalping_rules import (
    SPEC_DOC_NOTES,
    validate_average_target_cycles,
    validate_entry_wise_sl_ladder,
    validate_entry_wise_target_ladder,
    validate_fixed_target_cycles,
    validate_single_mode_trades,
    validate_strategy_rules,
)


pytestmark = pytest.mark.offline


def test_single_buy_multi_target_and_sell_multi_target_examples():
    # Example 2: BUY Multi Target (Target_1=110 Lot=1, Target_2=120 Lot=1, shared SL=90)
    buy_legs = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "110", "SL": "90", "Lot Size": "1", "ExitReason": "Target"},
        {"S.No": "2", "Entry Price": "100", "Target": "120", "SL": "90", "Lot Size": "1", "ExitReason": "Target"},
    ])
    res_buy = validate_single_mode_trades(
        buy_legs,
        trade_side="BUY",
        target_values=[10, 20],
        sl_value=10,
        lot_values=[1, 1],
    )
    assert res_buy.passed is True

    # Example 3: SELL Multi Target (90 Lot=1, 80 Lot=1, 70 Lot=2, shared SL=110)
    sell_legs = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "90", "SL": "110", "Lot Size": "1", "ExitReason": "Target"},
        {"S.No": "2", "Entry Price": "100", "Target": "80", "SL": "110", "Lot Size": "1", "ExitReason": "Target"},
        {"S.No": "3", "Entry Price": "100", "Target": "70", "SL": "110", "Lot Size": "2", "ExitReason": "Target"},
    ])
    res_sell = validate_single_mode_trades(
        sell_legs,
        trade_side="SELL",
        target_values=[10, 20, 30],
        sl_value=10,
        lot_values=[1, 1, 2],
    )
    assert res_sell.passed is True


def test_single_mode_catches_divergent_sl_and_wrong_lot_bug():
    buggy = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "110", "SL": "90", "Lot Size": "1"},
        {"S.No": "2", "Entry Price": "100", "Target": "120", "SL": "100", "Lot Size": "1"},  # wrong SL & wrong lot
    ])
    res = validate_single_mode_trades(
        buggy,
        trade_side="BUY",
        target_values=[10, 20],
        sl_value=10,
        lot_values=[1, 2],
    )
    assert res.passed is False
    assert "2.shared_sl" in res.mismatches
    assert "2.lot_2" in res.mismatches


def test_fixed_target_buy_and_sell_examples_and_leak_detection():
    # BUY Example: 100, 90, 80 all share Target=110
    buy_rows = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "110", "Exit Time": "10:00:00"},
        {"S.No": "2", "Entry Price": "90", "Target": "110", "Exit Time": "10:00:00"},
        {"S.No": "3", "Entry Price": "80", "Target": "110", "Exit Time": "10:00:00"},
    ])
    assert validate_fixed_target_cycles(buy_rows, trade_side="BUY", target_offset=10, reentry_offset=10).passed is True

    # SELL Example: 100, 110, 120 all share Target=90
    sell_rows = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "90", "Exit Time": "10:00:00"},
        {"S.No": "2", "Entry Price": "110", "Target": "90", "Exit Time": "10:00:00"},
        {"S.No": "3", "Entry Price": "120", "Target": "90", "Exit Time": "10:00:00"},
    ])
    assert validate_fixed_target_cycles(sell_rows, trade_side="SELL", target_offset=10, reentry_offset=10).passed is True

    # Bug injection: Entry_2 shifts Target to 100 (Entry Wise leak) & wrong direction
    buggy = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "110"},
        {"S.No": "2", "Entry Price": "110", "Target": "120"},
    ])
    res = validate_fixed_target_cycles(buggy, trade_side="BUY", target_offset=10, reentry_offset=10)
    assert res.passed is False
    assert "2.shared_target" in res.mismatches
    assert "2.reentry_direction" in res.mismatches


def test_entry_wise_target_examples_and_shared_target_leak_detection():
    buy_rows = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "110"},
        {"S.No": "2", "Entry Price": "90", "Target": "100"},
        {"S.No": "3", "Entry Price": "80", "Target": "90"},
    ])
    assert validate_entry_wise_target_ladder(buy_rows, trade_side="BUY", target_offset=10, reentry_offset=10).passed is True

    sell_rows = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "90"},
        {"S.No": "2", "Entry Price": "110", "Target": "100"},
        {"S.No": "3", "Entry Price": "120", "Target": "110"},
    ])
    assert validate_entry_wise_target_ladder(sell_rows, trade_side="SELL", target_offset=10, reentry_offset=10).passed is True

    # Bug injection: Entry_2 forced to share 110 (Fixed Target leak)
    buggy = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "110"},
        {"S.No": "2", "Entry Price": "90", "Target": "110"},
    ])
    res = validate_entry_wise_target_ladder(buggy, trade_side="BUY", target_offset=10)
    assert res.passed is False
    assert "2.target" in res.mismatches


def test_entry_wise_sl_buy_and_sell_examples_and_sl_bug_detection():
    buy_rows = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "110", "SL": "90", "ExitReason": "SL"},
        {"S.No": "2", "Entry Price": "110", "Target": "120", "SL": "100", "ExitReason": "SL"},
        {"S.No": "3", "Entry Price": "120", "Target": "130", "SL": "110", "Exit Price": "140", "ExitReason": "Fixed Target"},
    ])
    res_buy = validate_entry_wise_sl_ladder(
        buy_rows, trade_side="BUY", target_offset=10, sl_offset=10, fixed_target_price=140
    )
    assert res_buy.passed is True

    sell_rows = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "90", "SL": "110"},
        {"S.No": "2", "Entry Price": "110", "Target": "100", "SL": "120"},
        {"S.No": "3", "Entry Price": "120", "Target": "110", "SL": "130"},
    ])
    res_sell = validate_entry_wise_sl_ladder(
        sell_rows, trade_side="SELL", target_offset=10, sl_offset=10, fixed_target_price=80
    )
    assert res_sell.passed is True

    # Bug injection: wrong SL level on leg 2
    buggy = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "110", "SL": "90"},
        {"S.No": "2", "Entry Price": "110", "Target": "120", "SL": "95"},
    ])
    res_bad = validate_entry_wise_sl_ladder(buggy, trade_side="BUY", target_offset=10, sl_offset=10)
    assert res_bad.passed is False
    assert "2.sl" in res_bad.mismatches


def test_average_target_buy_sell_and_weighted_average_bug_detection():
    # BUY: [100, 90, 80] -> Avg=90 -> Exit=100
    buy_rows = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "100"},
        {"S.No": "2", "Entry Price": "90", "Target": "100"},
        {"S.No": "3", "Entry Price": "80", "Target": "100"},
    ])
    res_buy = validate_average_target_cycles(buy_rows, trade_side="BUY", target_offset=10)
    assert res_buy.passed is True
    assert res_buy.details["average_entry"] == "90.00"
    assert res_buy.details["expected_target"] == "100.00"

    # SELL: [100, 110, 120] -> Avg=110 -> Exit=100
    sell_rows = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "100"},
        {"S.No": "2", "Entry Price": "110", "Target": "100"},
        {"S.No": "3", "Entry Price": "120", "Target": "100"},
    ])
    res_sell = validate_average_target_cycles(sell_rows, trade_side="SELL", target_offset=10)
    assert res_sell.passed is True
    assert res_sell.details["average_entry"] == "110.00"
    assert res_sell.details["expected_target"] == "100.00"

    # Weighted average bug: qty 10 @ 100 and qty 30 @ 80 -> avg = 85 -> target = 95 (not unweighted 100!)
    weighted_bug = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Quantity": "10", "Target": "100"},
        {"S.No": "2", "Entry Price": "80", "Quantity": "30", "Target": "100"},
    ])
    res_w = validate_average_target_cycles(weighted_bug, trade_side="BUY", target_offset=10)
    assert res_w.passed is False
    assert res_w.details["average_method"] == "quantity_weighted"
    assert res_w.details["expected_target"] == "95.00"


def test_dispatcher_and_spec_doc_notes():
    rows = parse_dicts([
        {"S.No": "1", "Entry Price": "100", "Target": "110", "SL": "90"},
    ])
    for name in ("Single", "Fixed Target", "Entry Wise Target", "Entry Wise SL", "Average Target"):
        result = validate_strategy_rules(name, rows, trade_side="BUY", target_offset=10, sl_offset=10)
        assert result.passed is True

    with pytest.raises(ValueError, match="Unsupported Scalping strategy"):
        validate_strategy_rules("Mystery Mode", rows, trade_side="BUY", target_offset=10)

    assert set(SPEC_DOC_NOTES.keys()) == {"Fixed Target", "Entry Wise SL", "Average Target"}
