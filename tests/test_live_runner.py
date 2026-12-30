"""Offline tests for the live Scalping QA orchestrator validation helpers."""

from decimal import Decimal

import pytest

from run_live_scalping_qa import CreatedScript, validate_generated_records


pytestmark = pytest.mark.offline


def test_validate_generated_records_20pt_target_sl_pnl_and_cancelled():
    script = CreatedScript(
        strategy_name="Fixed Target",
        trade_side="BUY",
        unique_name="TEST_NIFTY_mly_Ft_000001",
        target_points=Decimal("20"),
        sl_points=Decimal("20"),
        fields_applied={"target(#bookingvalue)": "20", "sl_or_reentry(#reentryvalue)": "20"},
    )
    raw_rows = [
        {
            "S.No": "1",
            "Symbol": "NIFTY29DEC26F",
            "Trade": "BUY",
            "Entry Time": "09:20:00",
            "Entry Price": "500",
            "Exit Time": "09:25:00",
            "Exit Price": "522",
            "Target": "520",
            "SL": "480",
            "Quantity": "30",
            "PnL": "660",
            "ExitReason": "Target",
            "GroupN": "TEST_NIFTY_mly_Ft_000001",
        },
        {
            "S.No": "2",
            "Symbol": "NIFTY29DEC26F",
            "Trade": "BUY",
            "Entry Time": "09:30:00",
            "Entry Price": "0",
            "Exit Time": "09:30:50",
            "Exit Price": "0",
            "Target": "0",
            "SL": "0",
            "Quantity": "30",
            "PnL": "0",
            "ExitReason": "1m Timeframe Expired Cancel at 50s",
            "Status": "Cancelled",
            "GroupN": "TEST_NIFTY_mly_Ft_000001",
        },
    ]

    reports, meta = validate_generated_records(script, raw_rows)
    assert all(r.status == "PASS" for r in reports)
    assert meta["total_trades"] == 2
    assert meta["executed_trades"] == 1
    assert meta["cancelled_trades"] == 1
    assert meta["net_pnl"] == "660.00"
    assert meta["slippage_diagnostics"][0]["price_difference"] == "2"
    assert meta["slippage_diagnostics"][0]["classification"] == "FAVORABLE_SLIPPAGE"


def test_validate_generated_records_catches_wrong_target_and_blocks_missing_qty():
    script = CreatedScript(
        strategy_name="Fixed Target",
        trade_side="BUY",
        unique_name="TEST_NIFTY_BAD",
        target_points=Decimal("20"),
        sl_points=Decimal("20"),
        fields_applied={},
    )
    raw_rows = [
        {
            "S.No": "1",
            "Symbol": "NIFTY29DEC26F",
            "Trade": "BUY",
            "Entry Time": "09:20:00",
            "Entry Price": "500",
            "Exit Time": "09:25:00",
            "Exit Price": "515",
            "Target": "510",  # Wrong: expected 520
            "SL": "480",
            "Lot Size": "1",  # No Quantity -> BLOCKED
            "PnL": "450",
            "ExitReason": "Target",
            "GroupN": "TEST_NIFTY_BAD",
        }
    ]

    reports, _ = validate_generated_records(script, raw_rows)
    by_prefix = {r.test_case_id.split("-")[1]: r for r in reports}
    assert by_prefix["TSL"].status == "FAIL"
    assert by_prefix["PNL"].status == "BLOCKED"
