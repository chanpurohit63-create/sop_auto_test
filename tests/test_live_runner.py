"""Offline tests for the live Scalping QA orchestrator validation helpers."""

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

import run_live_scalping_qa as runner
from run_live_scalping_qa import CreatedScript, validate_generated_records
from script_quota_recovery import QuotaRecoveryResult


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


def test_quota_recovery_blocks_when_purchase_gated():
    page = MagicMock()
    cases = []
    recovery = QuotaRecoveryResult(
        error_detected=True,
        action_taken="PLAN_PURCHASE_BLOCKED",
        has_active_plan=True,
        available_balance=Decimal("2000"),
        note="allow_plan_purchase=False",
    )
    with (
        patch.object(runner, "open_add_script_form", side_effect=AssertionError("URL timeout")),
        patch.object(runner, "_read_visible_quota_message", return_value="You don't have script"),
        patch.object(runner, "_dismiss_result_dialog"),
        patch.object(runner, "handle_no_script_quota", return_value=recovery) as mock_recover,
    ):
        with pytest.raises(runner._QuotaBlockedError):
            runner._open_add_script_with_quota_recovery(
                page, case_id="LIVE-ADD-FIXED_TARGET", cases=cases
            )

    mock_recover.assert_called_once()
    assert len(cases) == 1
    assert cases[0].test_case_id == "LIVE-QUOTA-LIVE-ADD-FIXED_TARGET"
    assert cases[0].status == "BLOCKED"


def test_quota_recovery_retries_open_form_after_plan_purchased():
    page = MagicMock()
    cases = []
    recovery = QuotaRecoveryResult(
        error_detected=True,
        action_taken="PLAN_PURCHASED",
        has_active_plan=True,
        available_balance=Decimal("2000"),
        note="Confirmed",
    )
    with (
        patch.object(
            runner,
            "open_add_script_form",
            side_effect=[AssertionError("URL timeout"), None],
        ) as mock_open,
        patch.object(runner, "_read_visible_quota_message", return_value="You don't have script"),
        patch.object(runner, "_dismiss_result_dialog"),
        patch.object(runner, "handle_no_script_quota", return_value=recovery),
    ):
        runner._open_add_script_with_quota_recovery(
            page,
            case_id="LIVE-ADD-FIXED_TARGET",
            cases=cases,
            allow_plan_purchase=True,
        )

    assert mock_open.call_count == 2
    assert cases[0].status == "PASS"


def test_non_quota_error_reraises_without_calling_recovery():
    page = MagicMock()
    cases = []
    with (
        patch.object(runner, "open_add_script_form", side_effect=RuntimeError("boom")),
        patch.object(runner, "_read_visible_quota_message", return_value=""),
        patch.object(runner, "handle_no_script_quota") as mock_recover,
    ):
        with pytest.raises(RuntimeError, match="boom"):
            runner._open_add_script_with_quota_recovery(
                page, case_id="LIVE-ADD-FIXED_TARGET", cases=cases
            )

    mock_recover.assert_not_called()
    assert cases == []


def test_is_add_success_response_detects_popup_and_api_before_redirect():
    assert runner._is_add_success_response("Script Added !\nScript has been added successfully\nOK", []) is True
    assert runner._is_add_success_response(
        "",
        [{"endpoint": "/backend/ScalpingAddscript", "status": 200, "api_status": True}],
    ) is True
    assert runner._is_add_success_response("Warning ! Exit Time should be greater", []) is False
