"""Handle SOPTools "you don't have script" quota errors safely.

Decision flow (matches requested QA workflow):
  1. Detect the "don't have script" / quota-exhausted popup after clicking Add Script.
  2. Open the top-right Profile menu -> "My Plans" and verify an active plan exists.
  3. Open the top-right Profile menu -> "My Funds" and read available balance.
  4. If balance is 0 (or below min_balance):
       - With allow_fund_request=True: click "Add Money", enter request_amount
         (default: 1500), and click "Send" / "Submit".
       - Otherwise (default safe mode): report FUND_REQUEST_BLOCKED without
         submitting any financial request.
  5. If an active plan exists and balance > min_balance:
       - Go to left sidebar "Plans" (#/user/all/plan) -> "AddOn" tab.
       - With allow_plan_purchase=True: click "Buy" (scoped to addon_plan_name
         when provided) and confirm the popup.
       - Otherwise (default safe mode): leave the AddOn tab open read-only and
         report PLAN_PURCHASE_BLOCKED without purchasing anything.

NOTE ON SELECTORS:
  - Verified from application_inventory.json / live DOM snapshots:
      * Profile trigger in top <nav>: link containing user avatar (`img[alt="user"]`)
      * Profile menu labels: "My Plans", "My Funds"
      * Sidebar Plans link: `nav a[href="#/user/all/plan"]`
      * Plans tabs: "SOP", "AddOn"
  - NOT yet clicked live (billing/fund actions were gated during discovery):
      * Exact My Plans Active vs Expired card markup
      * Exact My Funds balance element markup
      * Exact Add Money modal input & Send button selectors
      * Exact AddOn card Buy button & confirm dialog text
  Always inspect in read-only mode (`--check-only`) first before enabling
  `--allow-fund-request` or `--allow-plan-purchase`.
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from decimal import Decimal

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import expect

from settings import APP_DIR
from utils.trade_calculator import ZERO, to_decimal


PLANS_URL = re.compile(r".*/#/user/all/plan/?(?:\?.*)?$", re.I)
NO_SCRIPT_PATTERNS = (
    re.compile(r"don'?t\s+have\s+(?:any\s+)?script", re.I),
    re.compile(r"no\s+script(?:s)?\s+(?:available|left|remaining)", re.I),
    re.compile(r"script\s+limit\s+(?:reached|exceeded)", re.I),
    re.compile(r"remaining\s*:\s*0\b", re.I),
    re.compile(r"insufficient\s+script", re.I),
    re.compile(r"purchase\s+(?:a\s+)?(?:plan|script)", re.I),
)
BALANCE_NUMBER_RE = re.compile(
    r"(?:available\s+balance|wallet\s+balance|balance)\D{0,20}(?:₹|rs\.?|inr)?\s*([0-9][0-9,]*(?:\.[0-9]+)?)",
    re.I,
)
CONFIRM_BUTTON_PATTERN = re.compile(r"^(Yes|Confirm|Buy|Proceed|OK)$", re.I)
DEFAULT_REQUEST_AMOUNT = Decimal("1500")
SCREENSHOT_DIR = APP_DIR / "reports" / "screenshots"


@dataclass
class QuotaRecoveryResult:
    """Structured outcome of checking/handling a no-script quota error."""

    error_detected: bool
    action_taken: str
    has_active_plan: bool | None = None
    plan_summary: str = ""
    available_balance: Decimal | None = None
    amount_requested: Decimal | None = None
    screenshot_path: str = ""
    note: str = ""


def is_no_script_quota_error(message: str) -> bool:
    """Return True if a popup/warning message indicates zero remaining scripts."""
    text = (message or "").strip()
    if not text:
        return False
    return any(pattern.search(text) for pattern in NO_SCRIPT_PATTERNS)


def _capture_screenshot(page, name: str) -> str:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SCREENSHOT_DIR / f"{name}.png"
    try:
        page.screenshot(path=str(path), full_page=True)
        return str(path)
    except Exception:
        return ""


def open_profile_menu(page) -> None:
    """Open the top-right user profile dropdown menu."""
    profile_trigger = page.locator('nav a:has(img[alt="user"])')
    if profile_trigger.count() == 0:
        profile_trigger = page.locator('nav a[href="#"]').last
    else:
        profile_trigger = profile_trigger.first

    expect(profile_trigger).to_be_visible(timeout=10000)
    profile_trigger.click()
    page.wait_for_timeout(300)


def _click_profile_item(page, label: str) -> None:
    open_profile_menu(page)
    item = page.get_by_role("link", name=re.compile(rf"^{re.escape(label)}$", re.I))
    if item.count() == 0:
        item = page.get_by_text(re.compile(rf"^{re.escape(label)}$", re.I))
    expect(item.first).to_be_visible(timeout=10000)
    item.first.click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)


def check_my_plans(page) -> tuple[bool, str]:
    """Open Profile -> My Plans and check whether an active plan is visible."""
    _click_profile_item(page, "My Plans")
    body_text = page.locator("body").inner_text()
    lower = body_text.casefold()

    # Check if there is an explicit "No Active Plan" indicator vs active wording.
    has_no_active = any(
        phrase in lower
        for phrase in ("no active plan", "no current plan", "no plan found", "0 active")
    )
    has_active_keyword = any(
        phrase in lower
        for phrase in ("active plan", "current plan", "status: active", "\nactive\n")
    )

    # Also check visible "Active" badge/tab content excluding "Expired" alone.
    active_badges = page.get_by_text(re.compile(r"^Active$", re.I)).count()
    expired_badges = page.get_by_text(re.compile(r"^Expired$", re.I)).count()

    has_active = (not has_no_active) and (has_active_keyword or active_badges > 0)
    summary = (
        f"active_badges={active_badges}, expired_badges={expired_badges}, "
        f"has_no_active_msg={has_no_active}"
    )
    return has_active, summary


def parse_balance_from_text(text: str) -> Decimal | None:
    """Extract an available balance Decimal from rendered My Funds page text."""
    match = BALANCE_NUMBER_RE.search(text or "")
    if not match:
        return None
    try:
        return to_decimal(match.group(1), "available_balance")
    except ValueError:
        return None


def check_my_funds_balance(page) -> Decimal | None:
    """Open Profile -> My Funds and read the available balance."""
    _click_profile_item(page, "My Funds")
    body_text = page.locator("body").inner_text()
    return parse_balance_from_text(body_text)


def request_add_money(
    page,
    amount: Decimal = DEFAULT_REQUEST_AMOUNT,
    *,
    allow_fund_request: bool = False,
) -> tuple[bool, str]:
    """Send an Add Money fund request on My Funds (gated by allow_fund_request)."""
    if amount <= ZERO:
        raise ValueError(f"Fund request amount must be positive; got {amount}.")

    if not allow_fund_request:
        return (
            False,
            f"BLOCKED: Add Money request for Rs {amount} skipped because "
            "allow_fund_request=False. Re-run with --allow-fund-request after approval.",
        )

    add_money_button = page.get_by_role("button", name=re.compile(r"Add\s*Money", re.I))
    expect(add_money_button.first).to_be_visible(timeout=10000)
    add_money_button.first.click()
    page.wait_for_timeout(400)

    # Prefer a modal/dialog input when present.
    dialog = page.locator('[role="dialog"]:visible, .modal:visible, .swal2-popup:visible')
    scope = dialog.first if dialog.count() > 0 else page
    amount_input = scope.locator(
        'input[name*="amount" i], input[id*="amount" i], '
        'input[placeholder*="amount" i], input[type="number"]'
    ).first
    expect(amount_input).to_be_visible(timeout=10000)
    amount_input.fill(str(amount))
    if amount_input.input_value().strip() != str(amount):
        raise AssertionError(
            f"Failed to fill Add Money amount {amount}; got {amount_input.input_value()!r}."
        )

    send_button = scope.get_by_role(
        "button", name=re.compile(r"^(Send|Send Request|Submit|Request)$", re.I)
    ).first
    expect(send_button).to_be_visible(timeout=10000)
    expect(send_button).to_be_enabled(timeout=10000)
    send_button.click()
    page.wait_for_timeout(800)

    # Capture and dismiss any confirmation/success alert if shown.
    popup = page.locator(".swal2-popup:visible")
    response_text = ""
    if popup.count() > 0:
        response_text = popup.first.inner_text().strip()
        confirm = popup.first.locator("button.swal2-confirm:visible")
        if confirm.count() > 0:
            try:
                confirm.first.click(timeout=3000)
            except PlaywrightTimeoutError:
                pass

    return True, f"Fund request submitted for Rs {amount}. {response_text}".strip()


def open_addon_plans_tab(page) -> None:
    """Navigate to left sidebar Plans -> AddOn tab (read-only view)."""
    plans_link = page.locator('nav a[href="#/user/all/plan"]')
    if plans_link.count() == 0:
        plans_link = page.get_by_role("link", name=re.compile(r"^Plans$", re.I))
    expect(plans_link.first).to_be_visible(timeout=10000)
    plans_link.first.click()
    expect(page).to_have_url(PLANS_URL, timeout=15000)
    page.wait_for_load_state("networkidle")

    addon_tab = page.get_by_role("tab", name=re.compile(r"^Add\s*On$", re.I))
    if addon_tab.count() == 0:
        addon_tab = page.get_by_role("button", name=re.compile(r"^Add\s*On$", re.I))
    expect(addon_tab.first).to_be_visible(timeout=10000)
    addon_tab.first.click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)


def buy_addon_plan(
    page,
    *,
    plan_name: str | None = None,
    allow_plan_purchase: bool = False,
) -> tuple[bool, str]:
    """Open Plans -> AddOn and purchase a plan (gated by allow_plan_purchase)."""
    open_addon_plans_tab(page)

    if not allow_plan_purchase:
        return (
            False,
            "BLOCKED: AddOn plan purchase skipped because allow_plan_purchase=False. "
            "Review plans on screen and re-run with --allow-plan-purchase after approval.",
        )

    if plan_name:
        card = page.locator(".card, [class*='plan' i]").filter(
            has_text=re.compile(re.escape(plan_name), re.I)
        ).first
        expect(card).to_be_visible(timeout=10000)
        buy_button = card.get_by_role("button", name=re.compile(r"\bBuy\b", re.I)).first
    else:
        buy_button = page.get_by_role("button", name=re.compile(r"\bBuy\b", re.I)).first

    expect(buy_button).to_be_visible(timeout=10000)
    expect(buy_button).to_be_enabled(timeout=10000)
    buy_button.click()

    confirmation = page.locator(".swal2-popup:visible")
    expect(confirmation).to_have_count(1, timeout=10000)
    popup_text = confirmation.inner_text().strip()
    confirm_button = confirmation.locator("button.swal2-confirm:visible")
    expect(confirm_button).to_have_count(1, timeout=10000)
    btn_text = confirm_button.inner_text().strip()
    if not CONFIRM_BUTTON_PATTERN.match(btn_text):
        raise AssertionError(
            f"Unexpected confirmation button label during Buy: {btn_text!r}."
        )
    confirm_button.click()
    page.wait_for_timeout(800)

    return True, f"AddOn plan purchase confirmed ({btn_text}). Popup: {popup_text}"


def handle_no_script_quota(
    page,
    popup_message: str,
    *,
    request_amount: Decimal = DEFAULT_REQUEST_AMOUNT,
    min_balance: Decimal = ZERO,
    addon_plan_name: str | None = None,
    allow_fund_request: bool = False,
    allow_plan_purchase: bool = False,
) -> QuotaRecoveryResult:
    """Inspect My Plans & My Funds and safely gate Add Money / AddOn Buy actions."""
    if not is_no_script_quota_error(popup_message):
        return QuotaRecoveryResult(
            error_detected=False,
            action_taken="NONE",
            note="Message did not match a no-script quota error.",
        )

    has_active_plan, plan_summary = check_my_plans(page)
    if not has_active_plan:
        shot = _capture_screenshot(page, "quota_no_active_plan")
        return QuotaRecoveryResult(
            error_detected=True,
            has_active_plan=False,
            plan_summary=plan_summary,
            action_taken="NO_ACTIVE_PLAN",
            screenshot_path=shot,
            note="No active plan found under Profile -> My Plans.",
        )

    balance = check_my_funds_balance(page)
    if balance is None:
        shot = _capture_screenshot(page, "quota_balance_unreadable")
        return QuotaRecoveryResult(
            error_detected=True,
            has_active_plan=True,
            plan_summary=plan_summary,
            available_balance=None,
            action_taken="BALANCE_UNREADABLE",
            screenshot_path=shot,
            note="Could not parse available balance on Profile -> My Funds.",
        )

    if balance <= min_balance:
        sent, note = request_add_money(
            page,
            amount=request_amount,
            allow_fund_request=allow_fund_request,
        )
        shot = _capture_screenshot(
            page,
            "quota_fund_request_sent" if sent else "quota_fund_request_blocked",
        )
        return QuotaRecoveryResult(
            error_detected=True,
            has_active_plan=True,
            plan_summary=plan_summary,
            available_balance=balance,
            amount_requested=request_amount if sent else None,
            action_taken="FUND_REQUEST_SENT" if sent else "FUND_REQUEST_BLOCKED",
            screenshot_path=shot,
            note=note,
        )

    bought, note = buy_addon_plan(
        page,
        plan_name=addon_plan_name,
        allow_plan_purchase=allow_plan_purchase,
    )
    shot = _capture_screenshot(
        page,
        "quota_plan_purchased" if bought else "quota_plan_purchase_blocked",
    )
    return QuotaRecoveryResult(
        error_detected=True,
        has_active_plan=True,
        plan_summary=plan_summary,
        available_balance=balance,
        action_taken="PLAN_PURCHASED" if bought else "PLAN_PURCHASE_BLOCKED",
        screenshot_path=shot,
        note=note,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Check Profile -> My Plans and My Funds when Add Script reports "
            "'you don't have script'. Financial actions (Add Money / Buy AddOn) "
            "are disabled by default unless explicitly enabled."
        )
    )
    parser.add_argument(
        "--message",
        default="You don't have script",
        help="Popup message text to trigger quota check.",
    )
    parser.add_argument(
        "--request-amount",
        type=Decimal,
        default=DEFAULT_REQUEST_AMOUNT,
        help="Add Money request amount in Rs (default: 1500).",
    )
    parser.add_argument(
        "--addon-plan",
        default=None,
        help="Optional AddOn plan name to target when buying.",
    )
    parser.add_argument(
        "--allow-fund-request",
        action="store_true",
        help="Explicitly allow submitting the Add Money request.",
    )
    parser.add_argument(
        "--allow-plan-purchase",
        action="store_true",
        help="Explicitly allow clicking Buy and confirming the AddOn plan popup.",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Launch Chromium in visible mode.",
    )
    args = parser.parse_args()

    from playwright.sync_api import sync_playwright
    from login import login

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headed)
        page = browser.new_page()
        try:
            login(page)
            result = handle_no_script_quota(
                page,
                args.message,
                request_amount=args.request_amount,
                addon_plan_name=args.addon_plan,
                allow_fund_request=args.allow_fund_request,
                allow_plan_purchase=args.allow_plan_purchase,
            )
            print("Result:", result)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
