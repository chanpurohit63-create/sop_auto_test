"""Live end-to-end Mock Trade QA runner for SOPTools Scalping strategies.

Workflow:
  1. Log in (reusing login.py — env vars or interactive prompt, never hardcoded).
  2. Safety guard: abort immediately if Live Trading is ON.
  3. Create Scalping Bot Mock Trade scripts across selected Target Selection
     strategies with a configured Target & SL offset (default: 20 points).
  4. Verify each script is Mock Trade and activate (Continue) it.
  5. Wait --wait-seconds (default: 600s / 10 min) while running READ-ONLY
     bug checks across other SOPTools modules (Option Chain, Trade Response,
     Net P&L, Panel Track, Tech/Last Pattern, Strategy Tag, Description,
     Tickets, Release & Updates, and Option/Pattern/Golden Add Script forms).
  6. Open Trade History for each created script, press Generate History, parse
     the UI table with utils/history_parser.py, export CSV, and validate
     Target/SL, PnL, cancellations, slippage diagnostics, and summary totals
     with Decimal precision.
  7. Write HTML + JSON report to reports/live_scalping_qa_report.{html,json}.
     Scripts are kept unless --cleanup is explicitly passed.
"""

from __future__ import annotations

import argparse
import re
import time
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from playwright.sync_api import expect

from add_script import _dismiss_result_dialog
from continue_script import _dashboard_table, _find_script_row, _verify_mock_trade
from csv_store import store_history_csv
from generate_history import _is_expected_no_data_response
from multi_strategy_bug_hunter import (
    DISCOVERABLE_STRATEGIES,
    audit_strategy_form_readonly,
)
from navigation import DASHBOARD_URL, navigate_to_current_scripts, open_add_script_form
from pages.dashboard_page import DashboardPage
from pages.login_page import LoginPage
from pages.option_chain_page import OptionChainPage
from pages.trade_history_page import TradeHistoryPage
from scalping_bug_hunter import (
    BugFinding,
    _attach_observers,
    _enforce_mock_trade,
    _select_expiry,
    _select_required_dropdown,
    check_live_trading_disabled,
)
from script_quota_recovery import (
    DEFAULT_REQUEST_AMOUNT,
    QuotaRecoveryResult,
    handle_no_script_quota,
    is_no_script_quota_error,
)
from settings import APP_DIR, IMAGES_DIR, SELECTED_MODEL, STRATEGY_TAB
from utils.history_parser import TradeRecord, parse_dicts
from utils.report_generator import TestCaseReport, write_reports
from utils.scalping_rules import validate_strategy_rules
from utils.trade_validator import (
    build_execution_diagnostic,
    compute_trade_summary,
    validate_cancelled_trade,
    validate_trade_pnl,
    validate_trade_target_sl,
)


REPORTS_DIR = APP_DIR / "reports"
SCREENSHOTS_DIR = REPORTS_DIR / "screenshots"
DEFAULT_STRATEGIES = (
    "Fixed Target",
    "Entry Wise Target",
    "Average Target",
    "Entry Wise SL",
    "Single",
)
READONLY_AUDIT_ROUTES = (
    ("Trade Response", '#/user/traderesponse'),
    ("Net P&L", '#/user/profitandloss'),
    ("Strategy Tag", '#/user/StrategyTag'),
    ("Panel Track", '#/user/pannel'),
    ("Tech Pattern", '#/user/technical/pattern'),
    ("Last Pattern", '#/user/lastpattern'),
    ("Description", '#/user/discription'),
    ("Tickets", '#/user/tickets'),
    ("Release & Updates", '#/user/release-updates'),
)


@dataclass
class CreatedScript:
    strategy_name: str
    trade_side: str
    unique_name: str
    target_points: Decimal
    sl_points: Decimal
    fields_applied: dict[str, str]


class _QuotaBlockedError(RuntimeError):
    """Raised when Add Script is blocked by a no-script quota error."""

    def __init__(self, result: QuotaRecoveryResult) -> None:
        super().__init__(result.note or result.action_taken)
        self.result = result


def _read_visible_quota_message(page) -> str:
    """Read any visible SweetAlert popup or toast notification text."""
    for selector in (
        ".swal2-popup:visible",
        '[role="alert"]:visible',
        '[role="status"]:visible',
        ".Toastify__toast:visible",
    ):
        locator = page.locator(selector)
        try:
            count = locator.count()
            for idx in range(count):
                text = locator.nth(idx).inner_text().strip()
                if is_no_script_quota_error(text):
                    return text
        except Exception:
            continue
    return ""


def _is_add_success_response(dialog_text: str, api_events: list[dict[str, Any]]) -> bool:
    """Detect successful script creation even before the SPA finishes redirecting."""
    lower = (dialog_text or "").casefold()
    if "script added" in lower or "added successfully" in lower:
        return True
    return any(
        "scalpingaddscript" in event.get("endpoint", "").casefold()
        and event.get("status", 0) < 400
        and event.get("api_status") is True
        for event in api_events
    )


def _open_add_script_with_quota_recovery(
    page,
    *,
    case_id: str,
    cases: list[TestCaseReport],
    request_amount: Decimal = DEFAULT_REQUEST_AMOUNT,
    addon_plan_name: str | None = None,
    allow_fund_request: bool = False,
    allow_plan_purchase: bool = False,
) -> None:
    """Open Add Script - Scalping; run quota recovery if a no-script popup blocks it."""
    try:
        open_add_script_form(page, STRATEGY_TAB)
        return
    except Exception:
        quota_msg = _read_visible_quota_message(page)
        if not quota_msg:
            raise

    print(f"[{case_id}] Quota error detected: {quota_msg!r}. Running quota recovery...")
    _dismiss_result_dialog(page)
    recovery = handle_no_script_quota(
        page,
        quota_msg,
        request_amount=request_amount,
        addon_plan_name=addon_plan_name,
        allow_fund_request=allow_fund_request,
        allow_plan_purchase=allow_plan_purchase,
    )
    quota_status = (
        "PASS"
        if recovery.action_taken == "PLAN_PURCHASED"
        else ("FAIL" if recovery.action_taken == "BALANCE_UNREADABLE" else "BLOCKED")
    )
    cases.append(
        TestCaseReport(
            test_case_id=f"LIVE-QUOTA-{case_id}",
            scenario="No-script quota recovery (My Plans -> My Funds -> Add Money / AddOn Buy)",
            preconditions=f"Triggered by popup: {quota_msg}",
            steps=[
                "Open Profile -> My Plans (check Active plan)",
                "Open Profile -> My Funds (check balance)",
                "Gate Add Money / AddOn Buy per CLI flags",
            ],
            expected_result="Active plan verified and quota resolved (or cleanly gated).",
            actual_result=f"{recovery.action_taken}: {recovery.note}",
            status=quota_status,
            bug_description="" if quota_status == "PASS" else recovery.note,
            screenshot_path=recovery.screenshot_path,
            diagnostics={
                "has_active_plan": recovery.has_active_plan,
                "plan_summary": recovery.plan_summary,
                "available_balance": (
                    None
                    if recovery.available_balance is None
                    else str(recovery.available_balance)
                ),
                "amount_requested": (
                    None
                    if recovery.amount_requested is None
                    else str(recovery.amount_requested)
                ),
            },
        )
    )
    if recovery.action_taken == "PLAN_PURCHASED":
        print(f"[{case_id}] AddOn plan purchased; retrying Add Script.")
        open_add_script_form(page, STRATEGY_TAB)
        return
    raise _QuotaBlockedError(recovery)


def _set_input_if_visible(page, selector: str, value: str) -> bool:
    locator = page.locator(selector)
    if locator.count() == 0:
        return False
    el = locator.first
    if not el.is_visible() or not el.is_enabled():
        return False
    el.fill(value)
    return el.input_value().strip() == value


def _set_target_and_sl_for_strategy(
    page,
    strategy_name: str,
    target_points: Decimal,
    sl_points: Decimal,
) -> dict[str, str]:
    """Populate 20-point Target & SL inputs dynamically based on visible strategy fields."""
    applied: dict[str, str] = {}
    target_str = str(target_points)
    sl_str = str(sl_points)

    # Known verified IDs (Fixed Target, Entry Wise Target, Average Target).
    if _set_input_if_visible(page, "#bookingvalue", target_str):
        applied["target(#bookingvalue)"] = target_str
    if _set_input_if_visible(page, "#reentryvalue", sl_str):
        applied["sl_or_reentry(#reentryvalue)"] = sl_str

    # Entry Wise SL requires Final Target Price * and has an SL Point input.
    if strategy_name == "Entry Wise SL":
        for selector in ("#finaltarget", 'input[placeholder*="Final Target" i]'):
            if _set_input_if_visible(page, selector, target_str):
                applied["final_target"] = target_str
                break
        for selector in ('input[placeholder*="Sl Point" i]', 'input[placeholder*="SL Point" i]'):
            if _set_input_if_visible(page, selector, sl_str):
                applied["sl_point"] = sl_str
                break

    # Single strategy uses Target 1 and Stop-Loss inputs.
    if strategy_name == "Single":
        for selector in ('input[placeholder*="Target 1" i]', '#bookingvalue'):
            if "target(#bookingvalue)" not in applied and _set_input_if_visible(page, selector, target_str):
                applied["target_1"] = target_str
                break
        for selector in ('input[placeholder*="Stop" i]', 'input[placeholder*="SL" i]'):
            if _set_input_if_visible(page, selector, sl_str):
                applied["stop_loss"] = sl_str
                break

    # Fallback: fill any visible target/sl text input still untouched if matching placeholder.
    if not any("target" in k for k in applied):
        target_box = page.locator('input[type="text"][placeholder*="Target" i]')
        if target_box.count() > 0 and target_box.first.is_visible() and target_box.first.is_enabled():
            target_box.first.fill(target_str)
            applied["target(placeholder)"] = target_str

    if not any("sl" in k or "stop" in k for k in applied):
        sl_box = page.locator('input[type="text"][placeholder*="Stop" i], input[type="text"][placeholder*="Sl" i]')
        if sl_box.count() > 0 and sl_box.first.is_visible() and sl_box.first.is_enabled():
            sl_box.first.fill(sl_str)
            applied["sl(placeholder)"] = sl_str

    return applied


def _capture_shot(page, label: str) -> str:
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", label).strip("_") or "shot"
    path = SCREENSHOTS_DIR / f"{safe}.png"
    try:
        page.screenshot(path=str(path), full_page=True)
        return str(path)
    except Exception:
        return ""


def create_and_continue_strategies(
    page,
    *,
    strategies: list[str],
    trade_side: str,
    target_points: Decimal,
    sl_points: Decimal,
    cases: list[TestCaseReport],
    findings: list[BugFinding],
    request_amount: Decimal = DEFAULT_REQUEST_AMOUNT,
    addon_plan_name: str | None = None,
    allow_fund_request: bool = False,
    allow_plan_purchase: bool = False,
) -> list[CreatedScript]:
    dashboard = DashboardPage(page)
    created: list[CreatedScript] = []
    quota_blocked_reason: str | None = None

    for strategy_name in strategies:
        case_id = f"LIVE-ADD-{re.sub(r'[^A-Z0-9]+', '_', strategy_name.upper()).strip('_')}"
        if quota_blocked_reason is not None:
            cases.append(
                TestCaseReport(
                    test_case_id=case_id,
                    scenario=f"Create & Continue Mock Trade Scalping script ({strategy_name})",
                    preconditions="Live Trading Off; Mock Trade enforced.",
                    steps=["Skipped due to unresolved script quota block on earlier strategy."],
                    expected_result="Script created as Mock Trade and active (Continue).",
                    actual_result=quota_blocked_reason,
                    status="BLOCKED",
                    bug_description=quota_blocked_reason,
                )
            )
            print(f"[{case_id}] BLOCKED: {quota_blocked_reason}")
            continue

        api_events: list[dict[str, Any]] = []
        detach = _attach_observers(page, case_id, findings, api_events)
        try:
            check_live_trading_disabled(page)
            _open_add_script_with_quota_recovery(
                page,
                case_id=case_id,
                cases=cases,
                request_amount=request_amount,
                addon_plan_name=addon_plan_name,
                allow_fund_request=allow_fund_request,
                allow_plan_purchase=allow_plan_purchase,
            )
            _select_expiry(page, "Monthly")
            _select_required_dropdown(page, "#targetselection", strategy_name, "Target Selection")
            page.wait_for_timeout(400)
            _select_required_dropdown(page, "#ttype", trade_side, "Transaction Type")
            _select_required_dropdown(page, "#tstype", "Point", "Measurement Type")

            applied = _set_target_and_sl_for_strategy(
                page, strategy_name, target_points, sl_points
            )
            _enforce_mock_trade(page)

            unique_input = page.locator("#group").first
            expect(unique_input).to_be_visible(timeout=10000)
            unique_name = unique_input.input_value().strip()
            if not unique_name:
                raise AssertionError(f"Unique Name was empty for {strategy_name}.")

            page.get_by_role("button", name="Add", exact=True).click()
            page.wait_for_timeout(1500)

            dialog = page.locator(".swal2-popup:visible")
            dialog_text = ""
            if dialog.count() > 0:
                try:
                    dialog_text = dialog.first.inner_text()
                except Exception:
                    dialog_text = ""

            succeeded = _is_add_success_response(dialog_text, api_events)
            if succeeded:
                _dismiss_result_dialog(page)
                expect(page).to_have_url(DASHBOARD_URL, timeout=15000)

            if not succeeded and not DASHBOARD_URL.fullmatch(str(page.url)):
                shot = _capture_shot(page, f"{case_id}_blocked")
                _dismiss_result_dialog(page)
                cases.append(
                    TestCaseReport(
                        test_case_id=case_id,
                        scenario=f"Create & Continue Mock Trade Scalping script ({strategy_name})",
                        preconditions="Live Trading Off; Mock Trade enforced.",
                        steps=[
                            "Open Add Script - Scalping",
                            f"Select {strategy_name}, {trade_side}, Point",
                            f"Set Target={target_points}, SL={sl_points}",
                            "Submit Add",
                        ],
                        expected_result="Script created on Dashboard and transitioned to Continue.",
                        actual_result=dialog_text.strip() or f"Remained on {page.url}",
                        status="BLOCKED",
                        bug_description=(
                            "App blocked creation (possibly script limit or required field)."
                        ),
                        screenshot_path=shot,
                    )
                )
                print(f"[{case_id}] BLOCKED: {dialog_text.strip() or page.url}")
                continue

            if not succeeded:
                _dismiss_result_dialog(page)
            navigate_to_current_scripts(page, STRATEGY_TAB)
            row = _find_script_row(page, unique_name)
            _, _, exec_col = _dashboard_table(page)
            _verify_mock_trade(row, exec_col, unique_name)

            # Activate (Continue) the Mock Trade script (wait_seconds=0 here;
            # the single shared 10-minute wait runs after all scripts are active).
            dashboard.continue_mock_script(unique_name, wait_seconds=0)

            item = CreatedScript(
                strategy_name=strategy_name,
                trade_side=trade_side,
                unique_name=unique_name,
                target_points=target_points,
                sl_points=sl_points,
                fields_applied=applied,
            )
            created.append(item)
            cases.append(
                TestCaseReport(
                    test_case_id=case_id,
                    scenario=f"Create & Continue Mock Trade Scalping script ({strategy_name})",
                    preconditions="Live Trading Off; Mock Trade enforced.",
                    steps=[
                        "Open Add Script - Scalping",
                        f"Select {strategy_name}, {trade_side}, Point",
                        f"Apply fields: {applied}",
                        "Submit Add, verify Mock Trade, click Discontinue->Continue",
                    ],
                    expected_result="Script created as Mock Trade and active (Continue).",
                    actual_result=f"Created & active: {unique_name} (fields={applied})",
                    status="PASS",
                )
            )
            print(f"[{case_id}] PASS: {unique_name} (fields={applied})")
        except _QuotaBlockedError as quota_err:
            quota_blocked_reason = f"{quota_err.result.action_taken}: {quota_err.result.note}"
            cases.append(
                TestCaseReport(
                    test_case_id=case_id,
                    scenario=f"Create & Continue Mock Trade Scalping script ({strategy_name})",
                    preconditions="Live Trading Off; Mock Trade enforced.",
                    steps=["Open Add Script - Scalping", "Trigger quota recovery"],
                    expected_result="Script created and active.",
                    actual_result=quota_blocked_reason,
                    status="BLOCKED",
                    bug_description=quota_blocked_reason,
                    screenshot_path=quota_err.result.screenshot_path,
                )
            )
            print(f"[{case_id}] BLOCKED: {quota_blocked_reason}")
        except Exception as error:
            shot = _capture_shot(page, f"{case_id}_fail")
            cases.append(
                TestCaseReport(
                    test_case_id=case_id,
                    scenario=f"Create & Continue Mock Trade Scalping script ({strategy_name})",
                    preconditions="Live Trading Off; Mock Trade enforced.",
                    steps=[f"Create and continue {strategy_name}"],
                    expected_result="Script created and active.",
                    actual_result=str(error),
                    status="FAIL",
                    bug_description=str(error),
                    screenshot_path=shot,
                )
            )
            print(f"[{case_id}] FAIL: {error}")
        finally:
            detach()

    return created


def run_readonly_checks_during_wait(
    page,
    *,
    total_wait_seconds: int,
    cases: list[TestCaseReport],
    findings: list[BugFinding],
    audit_other_forms: bool = True,
) -> None:
    """Use the wait window to hunt read-only bugs across other SOPTools modules."""
    deadline = time.monotonic() + max(0, total_wait_seconds)
    print(f"\n=== Wait & Read-Only Bug Hunt ({total_wait_seconds}s) ===")

    # 1. Option Chain read-only check.
    oc_case_id = "LIVE-OC-READONLY"
    oc_api: list[dict[str, Any]] = []
    detach = _attach_observers(page, oc_case_id, findings, oc_api)
    try:
        oc = OptionChainPage(page)
        oc.open()
        page.wait_for_timeout(1500)
        combos = oc.combobox_count()
        loading = oc.is_loading_contracts()
        actions = oc.has_option_action_buttons()
        status = "BLOCKED" if loading else "PASS"
        cases.append(
            TestCaseReport(
                test_case_id=oc_case_id,
                scenario="Option Chain read-only load & control check",
                preconditions="Authenticated session; no orders placed.",
                steps=["Open Option Chain", "Inspect comboboxes, loading state, BUY/SELL buttons"],
                expected_result="Contract details load without API/console errors.",
                actual_result=f"comboboxes={combos}, loading={loading}, actions={actions}",
                status=status,
                bug_description=(
                    "Option Chain remained on 'Loading contract details...'"
                    if loading
                    else ""
                ),
                screenshot_path=_capture_shot(page, oc_case_id) if loading else "",
            )
        )
        print(f"[{oc_case_id}] {status}: comboboxes={combos}, loading={loading}, actions={actions}")
    except Exception as error:
        cases.append(
            TestCaseReport(
                test_case_id=oc_case_id,
                scenario="Option Chain read-only load & control check",
                preconditions="Authenticated session; no orders placed.",
                steps=["Open Option Chain"],
                expected_result="Option Chain route loads.",
                actual_result=str(error),
                status="FAIL",
                bug_description=str(error),
                screenshot_path=_capture_shot(page, f"{oc_case_id}_fail"),
            )
        )
    finally:
        detach()

    # 2. Sidebar read-only routes (check loading stuck / API / JS errors).
    for label, href in READONLY_AUDIT_ROUTES:
        if time.monotonic() >= deadline:
            break
        route_id = f"LIVE-ROUTE-{re.sub(r'[^A-Z0-9]+', '_', label.upper()).strip('_')}"
        route_api: list[dict[str, Any]] = []
        before_count = len(findings)
        detach = _attach_observers(page, route_id, findings, route_api)
        try:
            link = page.locator(f'nav a[href="{href}"]')
            if link.count() == 0:
                cases.append(
                    TestCaseReport(
                        test_case_id=route_id,
                        scenario=f"Read-only route check: {label}",
                        preconditions="Authenticated session.",
                        steps=[f"Click sidebar link {label}"],
                        expected_result="Route loads cleanly without API/console errors.",
                        actual_result=f"Sidebar link not found for {href}",
                        status="BLOCKED",
                    )
                )
                continue
            link.first.click()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1000)
            new_issues = [f for f in findings[before_count:] if f.severity in {"HIGH", "MEDIUM"}]
            status = "FAIL" if new_issues else "PASS"
            cases.append(
                TestCaseReport(
                    test_case_id=route_id,
                    scenario=f"Read-only route check: {label}",
                    preconditions="Authenticated session.",
                    steps=[f"Open {label} ({href})", "Observe API responses and console errors"],
                    expected_result="No HTTP>=400, Status=false, or JS errors.",
                    actual_result=(
                        f"{len(new_issues)} issue(s) found"
                        if new_issues
                        else f"Loaded cleanly ({len(route_api)} API call(s))"
                    ),
                    status=status,
                    bug_description="; ".join(i.summary for i in new_issues[:3]),
                    screenshot_path=_capture_shot(page, route_id) if new_issues else "",
                )
            )
            print(f"[{route_id}] {status}: {len(new_issues)} issue(s)")
        except Exception as error:
            cases.append(
                TestCaseReport(
                    test_case_id=route_id,
                    scenario=f"Read-only route check: {label}",
                    preconditions="Authenticated session.",
                    steps=[f"Open {label}"],
                    expected_result="Route loads.",
                    actual_result=str(error),
                    status="FAIL",
                    bug_description=str(error),
                    screenshot_path=_capture_shot(page, f"{route_id}_fail"),
                )
            )
        finally:
            detach()

    # 3. Read-only dropdown probe on Option Strategy, Pattern, Golden Strategy.
    if audit_other_forms:
        for strategy in DISCOVERABLE_STRATEGIES:
            if time.monotonic() >= deadline:
                break
            before_count = len(findings)
            audit = audit_strategy_form_readonly(page, strategy, findings)
            new_issues = [f for f in findings[before_count:] if f.severity in {"HIGH", "MEDIUM"}]
            cases.append(
                TestCaseReport(
                    test_case_id=f"LIVE-FORM-{re.sub(r'[^A-Z0-9]+', '_', strategy.upper()).strip('_')}",
                    scenario=f"Read-only Add Script form dropdown audit ({strategy})",
                    preconditions="No form submission; execution dropdown untouched.",
                    steps=[f"Open Add Script - {strategy}", "Toggle non-execution dropdowns"],
                    expected_result="No empty/broken dropdowns or API/JS errors.",
                    actual_result=(
                        audit.error
                        or f"selects={audit.select_count}, inputs={audit.input_count}, "
                           f"diffs={len(audit.dynamic_field_diffs)}, issues={len(new_issues)}"
                    ),
                    status="FAIL" if (audit.error or new_issues) else "PASS",
                    bug_description=audit.error or "; ".join(i.summary for i in new_issues[:3]),
                )
            )

    # 4. Finish remaining wait window with periodic heartbeat logs.
    while True:
        remaining = int(deadline - time.monotonic())
        if remaining <= 0:
            break
        chunk = min(remaining, 60)
        print(f"Waiting for mock trades to execute... {remaining}s remaining.")
        page.wait_for_timeout(chunk * 1000)


def validate_generated_records(
    script: CreatedScript,
    raw_records: list[dict[str, str]],
) -> tuple[list[TestCaseReport], dict[str, Any]]:
    """Run all Decimal Target/SL, PnL, cancellation, slippage, and summary validators."""
    reports: list[TestCaseReport] = []
    parsed: list[TradeRecord] = parse_dicts(raw_records)
    executed = [r for r in parsed if not r.is_cancelled]
    cancelled = [r for r in parsed if r.is_cancelled]
    summary = compute_trade_summary(parsed)

    slippage_notes: list[dict[str, str]] = []
    for record in executed:
        tsl = validate_trade_target_sl(
            record,
            script.target_points,
            script.sl_points,
            measurement_type="Point",
            is_option=True,
        )
        reports.append(
            TestCaseReport(
                test_case_id=f"VAL-TSL-{script.unique_name}-{record.s_no or record.entry_time}",
                scenario=f"Target/SL calculation check ({script.strategy_name}, {script.trade_side})",
                preconditions=f"Target={script.target_points}pt, SL={script.sl_points}pt",
                steps=["Parse Trade History row", "Verify Entry +/- Target and SL with Decimal"],
                expected_result=f"Target={tsl.details.get('expected_target')}, SL={tsl.details.get('expected_sl')}",
                actual_result=tsl.summary,
                status="PASS" if tsl.passed else "FAIL",
                bug_description=str(tsl.mismatches) if tsl.mismatches else "",
                diagnostics=tsl.details,
            )
        )

        pnl_res = validate_trade_pnl(record)
        pnl_status = (
            "BLOCKED"
            if ("quantity" in pnl_res.missing_fields)
            else ("PASS" if pnl_res.passed else "FAIL")
        )
        reports.append(
            TestCaseReport(
                test_case_id=f"VAL-PNL-{script.unique_name}-{record.s_no or record.entry_time}",
                scenario=f"PnL calculation check ({record.symbol})",
                preconditions="Executed trade row with Entry, Exit, Quantity/Lot Size, PnL.",
                steps=["Resolve executed quantity", "Compute BUY/SELL Decimal PnL"],
                expected_result=f"Expected PnL={pnl_res.details.get('expected_pnl', 'requires qty')}",
                actual_result=pnl_res.summary,
                status=pnl_status,
                bug_description=(
                    str(pnl_res.mismatches)
                    if pnl_res.mismatches
                    else ("; ".join(pnl_res.warnings) if pnl_status == "BLOCKED" else "")
                ),
                diagnostics=pnl_res.details,
            )
        )

        diag = build_execution_diagnostic(record)
        slippage_notes.append(
            {
                "symbol": record.symbol,
                "exit_reason": diag.exit_reason,
                "configured_level": str(diag.configured_level),
                "actual_execution_price": str(diag.actual_execution_price),
                "price_difference": str(diag.price_difference),
                "classification": diag.classification,
            }
        )

    for record in cancelled:
        cxl = validate_cancelled_trade(record)
        reports.append(
            TestCaseReport(
                test_case_id=f"VAL-CXL-{script.unique_name}-{record.s_no or record.entry_time}",
                scenario=f"Cancelled trade check ({record.symbol})",
                preconditions="Cancelled trade must have 0 Entry/Exit/PnL and valid reason.",
                steps=["Verify Entry=0, Exit=0, PnL=0", "Verify ExitReason"],
                expected_result="Zero prices/PnL and valid cancellation reason.",
                actual_result=cxl.summary,
                status="PASS" if cxl.passed else "FAIL",
                bug_description=str(cxl.mismatches) if cxl.mismatches else "",
            )
        )

    if executed:
        rule_res = validate_strategy_rules(
            script.strategy_name,
            parsed,
            trade_side=script.trade_side,
            target_offset=script.target_points,
            sl_offset=script.sl_points,
            measurement_type="Point",
            is_option=True,
        )
        reports.append(
            TestCaseReport(
                test_case_id=f"VAL-RULE-{script.unique_name}",
                scenario=f"Strategy-logic rule check ({script.strategy_name})",
                preconditions=f"Official SOPTools rules for {script.strategy_name} ({script.trade_side}).",
                steps=["Group executed legs", "Check strategy-specific Target/SL/Re-entry/Avg invariants"],
                expected_result=f"All {script.strategy_name} invariants satisfied.",
                actual_result=rule_res.summary,
                status="PASS" if rule_res.passed else "FAIL",
                bug_description=str(rule_res.mismatches) if rule_res.mismatches else "",
                diagnostics={**rule_res.details, "warnings": rule_res.warnings},
            )
        )

    meta = {
        "total_trades": summary.total_trades,
        "executed_trades": summary.executed_trades,
        "cancelled_trades": summary.cancelled_trades,
        "winning_trades": summary.winning_trades,
        "losing_trades": summary.losing_trades,
        "gross_profit": str(summary.gross_profit),
        "gross_loss": str(summary.gross_loss),
        "net_pnl": str(summary.net_pnl),
        "slippage_diagnostics": slippage_notes,
    }
    return reports, meta


def generate_and_validate_histories(
    page,
    created_scripts: list[CreatedScript],
    cases: list[TestCaseReport],
    findings: list[BugFinding],
) -> None:
    history_page = TradeHistoryPage(page)
    today = date.today()
    from_date = today - timedelta(days=1)

    for script in created_scripts:
        case_id = f"LIVE-HIST-{script.unique_name}"
        hist_api: list[dict[str, Any]] = []
        detach = _attach_observers(page, case_id, findings, hist_api)
        try:
            history = history_page.generate(
                SELECTED_MODEL, script.unique_name, from_date, today
            )
            if not history.records:
                is_expected = _is_expected_no_data_response(history.no_records_message)
                cases.append(
                    TestCaseReport(
                        test_case_id=case_id,
                        scenario=f"Generate Trade History ({script.strategy_name})",
                        preconditions=f"Script {script.unique_name} ran in Mock Trade.",
                        steps=["Open Trade History", "Select script", "Click Generate History"],
                        expected_result="Trade history table generated or clear No Record Found.",
                        actual_result=history.no_records_message or "No rows returned.",
                        status="BLOCKED" if is_expected else "FAIL",
                        bug_description=(
                            ""
                            if is_expected
                            else f"Unexpected empty response: {history.no_records_message!r}"
                        ),
                        screenshot_path=_capture_shot(page, case_id),
                    )
                )
                print(f"[{case_id}] {'BLOCKED (NO DATA)' if is_expected else 'FAIL'}: {history.no_records_message}")
                continue

            matching = [
                row for row in history.records
                if row.get("GroupN", "").strip() == script.unique_name
            ] or history.records

            csv_path = REPORTS_DIR / f"history_{script.unique_name}.csv"
            store_history_csv(csv_path, history.headers, matching)

            val_reports, summary_meta = validate_generated_records(script, matching)
            cases.extend(val_reports)
            cases.append(
                TestCaseReport(
                    test_case_id=f"LIVE-SUM-{script.unique_name}",
                    scenario=f"Trade History summary ({script.strategy_name})",
                    preconditions=f"CSV saved to {csv_path.name}",
                    steps=["Aggregate executed/cancelled counts", "Sum gross profit/loss and net PnL"],
                    expected_result="Consistent trade counts and exact Decimal totals.",
                    actual_result=(
                        f"total={summary_meta['total_trades']}, "
                        f"executed={summary_meta['executed_trades']}, "
                        f"cancelled={summary_meta['cancelled_trades']}, "
                        f"net_pnl={summary_meta['net_pnl']}"
                    ),
                    status="PASS",
                    screenshot_path=_capture_shot(page, case_id),
                    diagnostics=summary_meta,
                )
            )
            print(f"[{case_id}] PASS: {len(matching)} row(s) validated -> {csv_path}")
        except Exception as error:
            cases.append(
                TestCaseReport(
                    test_case_id=case_id,
                    scenario=f"Generate Trade History ({script.strategy_name})",
                    preconditions=f"Script {script.unique_name} created as Mock Trade.",
                    steps=["Open Trade History", "Select script", "Click Generate History"],
                    expected_result="Generated history table parsed and validated.",
                    actual_result=str(error),
                    status="FAIL",
                    bug_description=str(error),
                    screenshot_path=_capture_shot(page, f"{case_id}_fail"),
                )
            )
            print(f"[{case_id}] FAIL: {error}")
        finally:
            detach()


def _finding_to_case(index: int, finding: BugFinding) -> TestCaseReport:
    return TestCaseReport(
        test_case_id=f"BUG-{index:03d}-{finding.category}",
        scenario=f"{finding.category} in {finding.case_name}",
        preconditions="Captured automatically during live QA run.",
        steps=[f"Monitor {finding.endpoint or finding.field or 'page'}"],
        expected_result="No API, console, DOM, or validation defects.",
        actual_result=finding.summary,
        status="FAIL" if finding.severity in {"HIGH", "MEDIUM"} else "PASS",
        bug_description=f"[{finding.severity}] {finding.summary}",
        screenshot_path=finding.screenshot,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Live Mock Trade QA runner: create Scalping strategies (20pt Target/SL), "
            "Continue, wait 10 minutes while running read-only bug checks on other "
            "modules, then Generate Trade History and validate all Decimal calculations."
        )
    )
    parser.add_argument(
        "--strategies",
        default=",".join(DEFAULT_STRATEGIES),
        help=f"Comma-separated Target Selection strategies (default: {','.join(DEFAULT_STRATEGIES)}).",
    )
    parser.add_argument("--side", default="BUY", choices=("BUY", "SELL"))
    parser.add_argument("--target", type=Decimal, default=Decimal("20"))
    parser.add_argument("--sl", type=Decimal, default=Decimal("20"))
    parser.add_argument("--wait-seconds", type=int, default=600)
    parser.add_argument("--cleanup", action="store_true", help="Delete ONLY the test scripts created in this run.")
    parser.add_argument("--skip-other-forms", action="store_true", help="Skip Option/Pattern/Golden read-only audits.")
    parser.add_argument(
        "--request-amount",
        type=Decimal,
        default=DEFAULT_REQUEST_AMOUNT,
        help="Add Money request amount in Rs when quota is blocked and balance is 0 (default: 1500).",
    )
    parser.add_argument(
        "--addon-plan",
        default=None,
        help="Optional AddOn plan name to target if buying a plan on quota block.",
    )
    parser.add_argument(
        "--allow-fund-request",
        action="store_true",
        help="Explicitly allow submitting an Add Money request when balance is 0.",
    )
    parser.add_argument(
        "--allow-plan-purchase",
        action="store_true",
        help="Explicitly allow clicking Buy and confirming an AddOn plan when active plan + balance > 0.",
    )
    parser.add_argument("--headed", action="store_true", help="Run Chromium in visible mode.")
    parser.add_argument("--dry-run", action="store_true", help="Show execution plan without logging in.")
    args = parser.parse_args()

    strategies = [s.strip() for s in args.strategies.split(",") if s.strip()]
    if args.dry_run:
        print("Planned Live Mock Trade QA Run:")
        print(f"  Strategies ({len(strategies)}): {strategies}")
        print(f"  Side: {args.side} | Target: {args.target} pts | SL: {args.sl} pts | Mode: Mock Trade")
        print(f"  Wait window: {args.wait_seconds}s (with read-only module & form bug hunt)")
        print(
            f"  Quota recovery: allow_fund_request={args.allow_fund_request}, "
            f"allow_plan_purchase={args.allow_plan_purchase}, "
            f"request_amount={args.request_amount}, addon_plan={args.addon_plan!r}"
        )
        print(f"  Cleanup created scripts: {args.cleanup}")
        return

    from playwright.sync_api import sync_playwright

    cases: list[TestCaseReport] = []
    findings: list[BugFinding] = []
    created_scripts: list[CreatedScript] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headed)
        page = browser.new_page()
        try:
            LoginPage(page).sign_in()
            created_scripts = create_and_continue_strategies(
                page,
                strategies=strategies,
                trade_side=args.side,
                target_points=args.target,
                sl_points=args.sl,
                cases=cases,
                findings=findings,
                request_amount=args.request_amount,
                addon_plan_name=args.addon_plan,
                allow_fund_request=args.allow_fund_request,
                allow_plan_purchase=args.allow_plan_purchase,
            )
            run_readonly_checks_during_wait(
                page,
                total_wait_seconds=args.wait_seconds,
                cases=cases,
                findings=findings,
                audit_other_forms=not args.skip_other_forms,
            )
            if created_scripts:
                generate_and_validate_histories(page, created_scripts, cases, findings)
            else:
                cases.append(
                    TestCaseReport(
                        test_case_id="LIVE-HIST-SKIPPED",
                        scenario="Generate Trade History",
                        preconditions="At least one Mock Trade script created.",
                        steps=["Open Trade History"],
                        expected_result="Validate generated mock trades.",
                        actual_result="No scripts were created in this run.",
                        status="BLOCKED",
                    )
                )
        finally:
            if args.cleanup and created_scripts:
                dashboard = DashboardPage(page)
                for script in created_scripts:
                    try:
                        dashboard.delete_mock_script(script.unique_name)
                    except Exception as cleanup_error:
                        print(f"Cleanup failed for {script.unique_name}: {cleanup_error}")
            browser.close()

    for idx, finding in enumerate(findings, 1):
        cases.append(_finding_to_case(idx, finding))

    json_path, html_path = write_reports(
        cases,
        output_dir=REPORTS_DIR,
        base_name="live_scalping_qa_report",
        title="SOPTools Live Mock Trade QA & Bug Report",
    )
    print(f"\nHTML report: {html_path}")
    print(f"JSON report: {json_path}")
    print(f"Total cases: {len(cases)} | Findings captured: {len(findings)}")


if __name__ == "__main__":
    main()
