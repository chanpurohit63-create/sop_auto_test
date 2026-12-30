"""Offline unit tests for script_quota_recovery.py (all safety gates verified)."""

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

import script_quota_recovery as qr


pytestmark = pytest.mark.offline


@pytest.mark.parametrize(
    "msg,expected",
    [
        ("You don't have script", True),
        ("You dont have any scripts left", True),
        ("Total: 6, Used: 6, Remaining: 0", True),
        ("Script limit reached. Please upgrade.", True),
        ("Script Added ! Script has been added successfully", False),
        ("", False),
    ],
)
def test_is_no_script_quota_error_detection(msg, expected):
    assert qr.is_no_script_quota_error(msg) is expected


def test_parse_balance_from_text():
    assert qr.parse_balance_from_text("Available Balance: ₹ 0.00") == Decimal("0.00")
    assert qr.parse_balance_from_text("Wallet Balance Rs. 2,500.50") == Decimal("2500.50")
    assert qr.parse_balance_from_text("No numeric info here") is None


def test_handle_quota_ignores_non_quota_message():
    res = qr.handle_no_script_quota(MagicMock(), "Network error occurred")
    assert res.error_detected is False
    assert res.action_taken == "NONE"


def test_handle_quota_zero_balance_blocks_fund_request_by_default():
    page = MagicMock()
    with (
        patch.object(qr, "check_my_plans", return_value=(True, "active=1")),
        patch.object(qr, "check_my_funds_balance", return_value=Decimal("0")),
        patch.object(qr, "_capture_screenshot", return_value="shot.png"),
    ):
        res = qr.handle_no_script_quota(page, "You don't have script")

    assert res.has_active_plan is True
    assert res.available_balance == Decimal("0")
    assert res.action_taken == "FUND_REQUEST_BLOCKED"
    assert res.amount_requested is None
    assert "allow_fund_request=False" in res.note


def test_handle_quota_zero_balance_sends_1500_when_explicitly_allowed():
    page = MagicMock()
    with (
        patch.object(qr, "check_my_plans", return_value=(True, "active=1")),
        patch.object(qr, "check_my_funds_balance", return_value=Decimal("0")),
        patch.object(qr, "request_add_money", return_value=(True, "Submitted")) as mock_req,
        patch.object(qr, "_capture_screenshot", return_value="shot.png"),
    ):
        res = qr.handle_no_script_quota(
            page,
            "You don't have script",
            request_amount=Decimal("1500"),
            allow_fund_request=True,
        )

    mock_req.assert_called_once_with(
        page, amount=Decimal("1500"), allow_fund_request=True
    )
    assert res.action_taken == "FUND_REQUEST_SENT"
    assert res.amount_requested == Decimal("1500")


def test_handle_quota_positive_balance_blocks_buy_by_default():
    page = MagicMock()
    with (
        patch.object(qr, "check_my_plans", return_value=(True, "active=1")),
        patch.object(qr, "check_my_funds_balance", return_value=Decimal("2000")),
        patch.object(qr, "open_addon_plans_tab") as mock_open,
        patch.object(qr, "_capture_screenshot", return_value="shot.png"),
    ):
        res = qr.handle_no_script_quota(page, "You don't have script")

    mock_open.assert_called_once_with(page)
    assert res.action_taken == "PLAN_PURCHASE_BLOCKED"
    assert "allow_plan_purchase=False" in res.note


def test_handle_quota_positive_balance_buys_addon_when_explicitly_allowed():
    page = MagicMock()
    with (
        patch.object(qr, "check_my_plans", return_value=(True, "active=1")),
        patch.object(qr, "check_my_funds_balance", return_value=Decimal("2000")),
        patch.object(qr, "buy_addon_plan", return_value=(True, "Confirmed")) as mock_buy,
        patch.object(qr, "_capture_screenshot", return_value="shot.png"),
    ):
        res = qr.handle_no_script_quota(
            page,
            "You don't have script",
            addon_plan_name="Scalping AddOn",
            allow_plan_purchase=True,
        )

    mock_buy.assert_called_once_with(
        page, plan_name="Scalping AddOn", allow_plan_purchase=True
    )
    assert res.action_taken == "PLAN_PURCHASED"


def test_handle_quota_stops_when_no_active_plan():
    page = MagicMock()
    with (
        patch.object(qr, "check_my_plans", return_value=(False, "active_badges=0")),
        patch.object(qr, "check_my_funds_balance") as mock_funds,
        patch.object(qr, "_capture_screenshot", return_value="shot.png"),
    ):
        res = qr.handle_no_script_quota(
            page,
            "You don't have script",
            allow_fund_request=True,
            allow_plan_purchase=True,
        )

    mock_funds.assert_not_called()
    assert res.action_taken == "NO_ACTIVE_PLAN"


def test_request_add_money_rejects_non_positive_amount():
    with pytest.raises(ValueError, match="positive"):
        qr.request_add_money(MagicMock(), Decimal("0"), allow_fund_request=True)
