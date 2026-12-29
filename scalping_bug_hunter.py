import argparse
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import expect

from add_script import _dismiss_result_dialog
from continue_script import _dashboard_table, _find_script_row, _verify_mock_trade
from delete_script import (
    _dashboard_action_table,
    _ensure_discontinue_state,
    _open_action_menu,
    delete_script,
)
from edit_script import (
    ALL_WEEKDAYS,
    EDITABLE_SELECT_FIELDS,
    EDITABLE_TEXT_FIELDS,
    EDITABLE_TIME_FIELDS,
    _click_edit_option,
    _compare_values,
    _read_form_values,
    _set_working_days,
    _submit_edit_form,
)
from navigation import DASHBOARD_URL, navigate_to_current_scripts, open_add_script_form
from settings import APP_DIR, STRATEGY_TAB


REPORT_DIR = APP_DIR / "audit_reports" / "scalping_bug_hunter"
REPORT_JSON_PATH = REPORT_DIR / "scalping_bug_report.json"
REPORT_MD_PATH = REPORT_DIR / "SCALPING_BUG_REPORT.md"

KNOWN_SCALPING_FIELDS: dict[str, str] = {
    **EDITABLE_TEXT_FIELDS,
    **EDITABLE_SELECT_FIELDS,
}
REQUIRED_SAFETY_MODE = "Mock Trade"
OK_DISMISS_PATTERN = re.compile(r"^(OK|Close|Done)$", re.I)


@dataclass(frozen=True)
class BugFinding:
    severity: str  # HIGH | MEDIUM | LOW
    category: str
    case_name: str
    summary: str
    field: str = ""
    expected: Any = None
    actual: Any = None
    endpoint: str = ""
    status_code: int | None = None
    screenshot: str = ""


@dataclass(frozen=True)
class ScalpingTestCase:
    name: str
    target_selection: str
    trade_side: str
    expiry_type: str = "Monthly"
    measurement_type: str = "Point"
    hold_exit: str = "Hold"
    increment_type: str = "Addition"
    exit_day: str = "Intraday"
    add_fields: dict[str, Any] = field(default_factory=dict)
    edit_fields: dict[str, Any] = field(default_factory=dict)
    expect_add_rejected: bool = False
    quick: bool = False


@dataclass
class CaseOutcome:
    name: str
    status: str  # PASS | BUG_FOUND | ERROR | SKIPPED
    unique_name: str = ""
    target_selection: str = ""
    trade_side: str = ""
    add_mismatches: dict[str, tuple[Any, Any]] = field(default_factory=dict)
    edit_mismatches: dict[str, tuple[Any, Any]] = field(default_factory=dict)
    api_events: list[dict[str, Any]] = field(default_factory=list)
    visible_fields_on_add: list[str] = field(default_factory=list)
    cleaned_up: bool = False
    error: str = ""


def build_default_cases(
    *,
    quick: bool = False,
    probe_validation: bool = False,
) -> list[ScalpingTestCase]:
    cases = [
        ScalpingTestCase(
            name="fixed_target_buy_point",
            target_selection="Fixed Target",
            trade_side="BUY",
            expiry_type="Monthly",
            measurement_type="Point",
            hold_exit="Hold",
            increment_type="Addition",
            exit_day="Intraday",
            add_fields={
                "bookingvalue": "20",
                "reentryvalue": "10",
                "lot": "1",
                "tradecount": "5",
                "exitday": "Intraday",
            },
            edit_fields={
                "bookingvalue": "35",
                "reentryvalue": "15",
                "tstype": "Percentage",
                "holdexit": "Exit",
                "lot": "2",
                "tradecount": "8",
                "profit": "1000",
                "loss": "500",
                "stepup": "2",
                "incrementtype": "Multiplication",
                "incrementvalue": "1",
                "entrytime": "09:20:00",
                "exittime": "15:10:00",
                "exitday": "Delivery",
                "workingday": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
            },
            quick=True,
        ),
        ScalpingTestCase(
            name="fixed_target_sell_percentage_delivery",
            target_selection="Fixed Target",
            trade_side="SELL",
            expiry_type="Monthly",
            measurement_type="Percentage",
            hold_exit="Exit",
            increment_type="Multiplication",
            exit_day="Delivery",
            add_fields={
                "bookingvalue": "5",
                "reentryvalue": "2",
                "lot": "1",
                "exitday": "Delivery",
            },
            edit_fields={
                "bookingvalue": "8",
                "reentryvalue": "3",
                "tstype": "Point",
                "holdexit": "Hold",
                "lot": "2",
                "exitday": "Intraday",
            },
        ),
        ScalpingTestCase(
            name="entry_wise_target_buy_point",
            target_selection="Entry Wise Target",
            trade_side="BUY",
            expiry_type="Monthly",
            measurement_type="Point",
            hold_exit="Hold",
            increment_type="Addition",
            exit_day="Intraday",
            add_fields={"lot": "1", "tradecount": "5", "exitday": "Intraday"},
            edit_fields={"lot": "2", "holdexit": "Exit", "exitday": "Delivery"},
            quick=True,
        ),
        ScalpingTestCase(
            name="average_target_sell_percentage",
            target_selection="Average Target",
            trade_side="SELL",
            expiry_type="Monthly",
            measurement_type="Percentage",
            hold_exit="Exit",
            increment_type="Multiplication",
            exit_day="Delivery",
            add_fields={"lot": "1", "exitday": "Delivery"},
            edit_fields={"lot": "2", "holdexit": "Hold", "exitday": "Intraday"},
        ),
        ScalpingTestCase(
            name="entry_wise_sl_buy_point",
            target_selection="Entry Wise SL",
            trade_side="BUY",
            expiry_type="Monthly",
            measurement_type="Point",
            hold_exit="Hold",
            increment_type="Addition",
            exit_day="Intraday",
            add_fields={"lot": "1", "exitday": "Intraday"},
            edit_fields={"lot": "2", "holdexit": "Exit", "exitday": "Delivery"},
        ),
        ScalpingTestCase(
            name="single_sell_point_delivery",
            target_selection="Single",
            trade_side="SELL",
            expiry_type="Monthly",
            measurement_type="Point",
            hold_exit="Exit",
            increment_type="Addition",
            exit_day="Delivery",
            add_fields={"lot": "1", "exitday": "Delivery"},
            edit_fields={"lot": "2", "holdexit": "Hold", "exitday": "Intraday"},
            quick=True,
        ),
        ScalpingTestCase(
            name="fixed_target_next_month_buy",
            target_selection="Fixed Target",
            trade_side="BUY",
            expiry_type="Next Month",
            measurement_type="Point",
            hold_exit="Hold",
            increment_type="Addition",
            exit_day="Delivery",
            add_fields={"bookingvalue": "25", "reentryvalue": "12", "lot": "1", "exitday": "Delivery"},
            edit_fields={"bookingvalue": "30", "exitday": "Intraday"},
        ),
    ]

    validation_cases = [
        ScalpingTestCase(
            name="validation_zero_lot_should_reject",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "lot": "0"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="validation_negative_lot_should_reject",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "lot": "-1"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="validation_inverted_first_trade_range_should_reject",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={
                "bookingvalue": "10",
                "firsttradelowerprice": "500",
                "firsttradehigherprice": "100",
            },
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="validation_negative_max_loss_should_reject",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "loss": "-500"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="validation_exit_before_entry_time_should_reject",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={
                "bookingvalue": "10",
                "entrytime": "14:00:00",
                "exittime": "10:00:00",
            },
            expect_add_rejected=True,
        ),
    ]

    selected = [case for case in cases if case.quick] if quick else list(cases)
    if probe_validation:
        selected.extend(validation_cases)
    return selected


def sanitize_endpoint(url: str) -> str:
    """Keep only the scheme-free route path, stripping query strings and account IDs."""
    parsed = urlparse(url)
    path = parsed.path or url
    segments = path.split("/")
    sanitized: list[str] = []
    for index, segment in enumerate(segments):
        prev = segments[index - 1].casefold() if index > 0 else ""
        if prev in {
            "dashboard",
            "profile",
            "tradingstatus",
            "clientstrategytag",
            "chartingplatformdata",
            "chartallotstretegy",
            "scalping",
        } and segment:
            sanitized.append("{redacted}")
        else:
            sanitized.append(segment)
    return "/".join(sanitized)


def check_live_trading_disabled(page) -> None:
    """Refuse to run mutation tests if the header shows Live Trading active."""
    live_on = page.locator("text=/^Live Trading On$/i")
    if live_on.count() == 0:
        return
    is_active = live_on.first.evaluate(
        """element => {
            const cls = (element.className || "").toString().toLowerCase();
            const parentCls = (element.parentElement && element.parentElement.className || "").toString().toLowerCase();
            const style = window.getComputedStyle(element);
            const activeClass = cls.includes("active") || parentCls.includes("active");
            const pressed = element.getAttribute("aria-pressed") === "true";
            const checked = element.getAttribute("aria-checked") === "true";
            return pressed || checked || (activeClass && style.pointerEvents !== "none");
        }"""
    )
    if is_active:
        raise RuntimeError(
            "Safety abort: Live Trading appears to be ON. Disable Live Trading "
            "before running scalping_bug_hunter.py."
        )


def _save_screenshot(page, name: str) -> str:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "shot"
    path = REPORT_DIR / f"{safe_name}.png"
    try:
        page.screenshot(path=str(path), full_page=True)
        return str(path)
    except Exception:
        return ""


def _inspect_form_dom_bugs(page, case_name: str, findings: list[BugFinding]) -> list[str]:
    audit = page.evaluate(
        """() => {
            const isVisible = (el) => {
                const style = window.getComputedStyle(el);
                const rect = el.getBoundingClientRect();
                return style.display !== "none" && style.visibility !== "hidden" && rect.width > 0 && rect.height > 0;
            };
            const idCounts = {};
            for (const el of document.querySelectorAll("[id]")) {
                if (!el.id) continue;
                idCounts[el.id] = (idCounts[el.id] || 0) + 1;
            }
            const duplicateIds = Object.fromEntries(
                Object.entries(idCounts).filter(([, count]) => count > 1)
            );
            const visibleIds = [];
            const unlabeled = [];
            for (const el of document.querySelectorAll("input, select, textarea")) {
                if (!isVisible(el)) continue;
                if (el.id) visibleIds.push(el.id);
                const hasExplicitLabel = Boolean(el.labels && el.labels.length);
                const hasAria = Boolean(el.getAttribute("aria-label") || el.getAttribute("aria-labelledby"));
                const hasPlaceholder = Boolean(el.getAttribute("placeholder"));
                if (!hasExplicitLabel && !hasAria && !hasPlaceholder) {
                    unlabeled.push({
                        tag: el.tagName.toLowerCase(),
                        id: el.id || "",
                        name: el.name || "",
                        type: el.type || ""
                    });
                }
            }
            return { duplicateIds, visibleIds, unlabeled };
        }"""
    )

    for dup_id, count in audit.get("duplicateIds", {}).items():
        findings.append(
            BugFinding(
                severity="LOW",
                category="A11Y_DOM",
                case_name=case_name,
                field=dup_id,
                summary=f"Duplicate DOM id '{dup_id}' found {count} times on form.",
                expected=1,
                actual=count,
            )
        )
    for item in audit.get("unlabeled", []):
        findings.append(
            BugFinding(
                severity="LOW",
                category="A11Y_DOM",
                case_name=case_name,
                field=item.get("id") or item.get("name") or item.get("tag", ""),
                summary="Visible form control has no label, aria-label, or placeholder.",
            )
        )
    return list(audit.get("visibleIds", []))


def _select_expiry(page, expiry_type: str) -> None:
    controls = page.locator(".react-select__control")
    if controls.count() < 4:
        raise AssertionError(
            f"Expected at least 4 react-select controls for Symbol Selection; found {controls.count()}."
        )
    expiry_control = controls.nth(3)
    expiry_control.click()
    option = page.get_by_role("option", name=expiry_type, exact=True)
    if option.count() == 0:
        page.keyboard.type(expiry_type)
    expect(option.first).to_be_visible(timeout=5000)
    option.first.click()
    expect(expiry_control).to_contain_text(expiry_type)


def _fill_visible_field(page, key: str, value: Any) -> bool:
    """Fill a field only if present, visible, and enabled. Returns True if applied."""
    if key == "workingday":
        if page.locator("input#multiSelection").count() == 0:
            return False
        _set_working_days(page, list(value))
        return True

    if key in EDITABLE_TIME_FIELDS:
        index = EDITABLE_TIME_FIELDS[key]
        inputs = page.locator('input[placeholder="hh:mm:ss"]')
        if inputs.count() <= index:
            return False
        time_input = inputs.nth(index)
        if not time_input.is_visible() or not time_input.is_enabled():
            return False
        time_input.click()
        time_input.press("Control+a")
        time_input.fill(str(value))
        return True

    selector = KNOWN_SCALPING_FIELDS.get(key)
    if not selector:
        return False
    locator = page.locator(selector)
    if locator.count() == 0:
        return False
    control = locator.first
    if not control.is_visible() or not control.is_enabled():
        return False

    if key in EDITABLE_SELECT_FIELDS:
        available = control.evaluate(
            "el => Array.from(el.options).filter(o => !o.disabled).map(o => o.value)"
        )
        if str(value) not in available:
            return False
        control.select_option(str(value))
    else:
        control.fill(str(value))
    return True


def _select_required_dropdown(page, selector: str, value: str, label: str) -> None:
    field_locator = page.locator(selector).first
    expect(field_locator).to_be_visible(timeout=10000)
    expect(field_locator).to_be_enabled(timeout=10000)
    field_locator.select_option(value)
    actual = field_locator.input_value().strip()
    if actual != value:
        raise AssertionError(f"Could not set {label} to {value!r}; got {actual!r}.")


def _enforce_mock_trade(page) -> None:
    execution = page.locator("#tradeexecution").first
    expect(execution).to_be_visible(timeout=10000)
    execution.select_option(label=REQUIRED_SAFETY_MODE)
    if execution.input_value().strip().casefold() != REQUIRED_SAFETY_MODE.casefold():
        raise AssertionError(
            "Refusing to submit: Trade Execution is not set to 'Mock Trade'."
        )


def _attach_observers(
    page,
    case_name: str,
    findings: list[BugFinding],
    api_events: list[dict[str, Any]],
):
    def on_response(response) -> None:
        url = response.url
        if "/backend/" not in url:
            return
        endpoint = sanitize_endpoint(url)
        status = response.status
        event: dict[str, Any] = {
            "method": response.request.method,
            "endpoint": endpoint,
            "status": status,
        }
        try:
            body = response.json()
            if isinstance(body, dict):
                event["api_status"] = body.get("Status")
                event["message"] = str(body.get("message", ""))
                data = body.get("Data")
                if isinstance(data, dict):
                    event["data_keys"] = sorted(data.keys())
                if body.get("Status") is False and status < 400:
                    findings.append(
                        BugFinding(
                            severity="MEDIUM",
                            category="API_ERROR",
                            case_name=case_name,
                            endpoint=endpoint,
                            status_code=status,
                            summary=f"API returned HTTP {status} with Status=false: {event['message']}",
                        )
                    )
        except Exception:
            pass

        api_events.append(event)
        if status >= 400:
            findings.append(
                BugFinding(
                    severity="HIGH",
                    category="API_ERROR",
                    case_name=case_name,
                    endpoint=endpoint,
                    status_code=status,
                    summary=f"HTTP {status} from {response.request.method} {endpoint}",
                )
            )

    def on_console(message) -> None:
        if message.type == "error":
            findings.append(
                BugFinding(
                    severity="MEDIUM",
                    category="CONSOLE_ERROR",
                    case_name=case_name,
                    summary=message.text[:300],
                )
            )

    def on_pageerror(error) -> None:
        findings.append(
            BugFinding(
                severity="HIGH",
                category="PAGE_ERROR",
                case_name=case_name,
                summary=str(error)[:300],
            )
        )

    page.on("response", on_response)
    page.on("console", on_console)
    page.on("pageerror", on_pageerror)

    def detach() -> None:
        for event_name, handler in (
            ("response", on_response),
            ("console", on_console),
            ("pageerror", on_pageerror),
        ):
            try:
                page.remove_listener(event_name, handler)
            except Exception:
                pass

    return detach


def _record_mismatches(
    findings: list[BugFinding],
    case_name: str,
    phase: str,
    mismatches: dict[str, tuple[Any, Any]],
    screenshot: str = "",
) -> None:
    for field_name, (expected, actual) in mismatches.items():
        findings.append(
            BugFinding(
                severity="HIGH",
                category="SILENT_REVERT",
                case_name=case_name,
                field=field_name,
                expected=expected,
                actual=actual,
                screenshot=screenshot,
                summary=(
                    f"[{phase}] Field '{field_name}' reverted after save: "
                    f"expected {expected!r}, got {actual!r}."
                ),
            )
        )


def _check_missing_api_keys(
    api_events: list[dict[str, Any]],
    endpoint_hint: str,
    submitted_fields: dict[str, Any],
    case_name: str,
    findings: list[BugFinding],
) -> None:
    matching = [
        event for event in api_events
        if endpoint_hint.casefold() in event.get("endpoint", "").casefold()
        and event.get("data_keys")
    ]
    if not matching:
        return
    data_keys = set(matching[-1]["data_keys"])
    if "exitday" in submitted_fields and "exitday" not in data_keys:
        findings.append(
            BugFinding(
                severity="HIGH",
                category="API_CONTRACT",
                case_name=case_name,
                field="exitday",
                endpoint=matching[-1]["endpoint"],
                status_code=matching[-1].get("status"),
                summary=(
                    f"{matching[-1]['endpoint']} response Data omitted 'exitday' "
                    "even though it was submitted on the form."
                ),
            )
        )


def _read_visible_expected_values(page, expected: dict[str, Any]) -> dict[str, Any]:
    return _read_form_values(page, list(expected.keys()))


def _wait_for_edit_form_hydrated(page, timeout_ms: int = 8000) -> None:
    """Wait until React populates Edit form dropdowns before reading or editing."""
    elapsed = 0
    step_ms = 250
    while elapsed < timeout_ms:
        hydrated = True
        for selector in ("#tstype", "#holdexit", "#exitday", "#tradeexecution"):
            locator = page.locator(selector)
            if locator.count() > 0 and locator.first.is_visible():
                if not locator.first.input_value().strip():
                    hydrated = False
                    break
        if hydrated:
            return
        page.wait_for_timeout(step_ms)
        elapsed += step_ms


def _handle_add_rejection_check(
    page,
    case: ScalpingTestCase,
    unique_name: str,
    findings: list[BugFinding],
    outcome: CaseOutcome,
) -> None:
    page.wait_for_timeout(1500)
    dialog_text = ""
    dialog = page.locator(".swal2-popup:visible")
    if dialog.count() > 0:
        try:
            dialog_text = dialog.first.inner_text()
        except Exception:
            dialog_text = ""

    add_succeeded = any(
        "scalpingaddscript" in event.get("endpoint", "").casefold()
        and event.get("status", 0) < 400
        and event.get("api_status") is True
        for event in outcome.api_events
    )
    success_dialog = (
        "added successfully" in dialog_text.casefold()
        or "script added" in dialog_text.casefold()
    )

    if DASHBOARD_URL.fullmatch(str(page.url)) or add_succeeded or success_dialog:
        _dismiss_result_dialog(page)
        screenshot = _save_screenshot(page, f"{case.name}_validation_bypass")
        findings.append(
            BugFinding(
                severity="HIGH",
                category="VALIDATION_BYPASS",
                case_name=case.name,
                screenshot=screenshot,
                summary=(
                    f"Invalid script input ({case.name}) was ACCEPTED and redirected "
                    f"to Dashboard (script: {unique_name})."
                    + (f" Response: {dialog_text.strip()}" if dialog_text.strip() else "")
                ),
            )
        )
        outcome.status = "BUG_FOUND"
        outcome.unique_name = unique_name
        return

    if dialog.count() > 0:
        print(f"[{case.name}] Properly rejected with dialog: {dialog_text}")
        button = dialog.first.get_by_role("button", name=OK_DISMISS_PATTERN).first
        if button.count() > 0 and button.is_visible():
            try:
                button.click(timeout=2000)
            except PlaywrightTimeoutError:
                pass
    outcome.status = "PASS"


def run_case(
    page,
    case: ScalpingTestCase,
    *,
    findings: list[BugFinding],
    keep_scripts: bool = False,
) -> CaseOutcome:
    api_events: list[dict[str, Any]] = []
    outcome = CaseOutcome(
        name=case.name,
        status="PASS",
        target_selection=case.target_selection,
        trade_side=case.trade_side,
        api_events=api_events,
    )
    detach = _attach_observers(page, case.name, findings, api_events)
    created_name = ""

    try:
        check_live_trading_disabled(page)
        open_add_script_form(page, STRATEGY_TAB)

        _select_expiry(page, case.expiry_type)
        _select_required_dropdown(
            page, "#targetselection", case.target_selection, "Target Selection"
        )
        page.wait_for_timeout(400)
        _select_required_dropdown(page, "#ttype", case.trade_side, "Transaction Type")
        _select_required_dropdown(
            page, "#tstype", case.measurement_type, "Measurement Type"
        )

        outcome.visible_fields_on_add = _inspect_form_dom_bugs(page, case.name, findings)

        applied_add: dict[str, Any] = {
            "tstype": case.measurement_type,
        }
        if _fill_visible_field(page, "holdexit", case.hold_exit):
            applied_add["holdexit"] = case.hold_exit
        if _fill_visible_field(page, "incrementtype", case.increment_type):
            applied_add["incrementtype"] = case.increment_type
        if _fill_visible_field(page, "exitday", case.exit_day):
            applied_add["exitday"] = case.exit_day

        for key, value in case.add_fields.items():
            if _fill_visible_field(page, key, value):
                applied_add[key] = value

        _enforce_mock_trade(page)
        unique_input = page.locator("#group").first
        expect(unique_input).to_be_visible(timeout=10000)
        created_name = unique_input.input_value().strip()
        if not created_name:
            raise AssertionError("Add form did not generate a Unique Name.")
        outcome.unique_name = created_name

        page.get_by_role("button", name="Add", exact=True).click()

        if case.expect_add_rejected:
            _handle_add_rejection_check(page, case, created_name, findings, outcome)
            if outcome.status != "BUG_FOUND":
                created_name = ""
            return outcome

        expect(page).to_have_url(DASHBOARD_URL, timeout=15000)
        _dismiss_result_dialog(page)
        navigate_to_current_scripts(page, STRATEGY_TAB)

        if page.get_by_text(created_name, exact=True).count() == 0:
            findings.append(
                BugFinding(
                    severity="MEDIUM",
                    category="STALE_UI",
                    case_name=case.name,
                    summary=f"Newly added script {created_name} was not visible without reload.",
                )
            )
            page.reload(wait_until="networkidle")
            navigate_to_current_scripts(page, STRATEGY_TAB)

        row = _find_script_row(page, created_name)
        _, _, exec_col, action_col = _dashboard_action_table(page)
        _verify_mock_trade(row, exec_col, created_name)

        # Verify Add persistence by opening Edit (read-only).
        row = _ensure_discontinue_state(
            page, row, created_name, exec_col, verify_mock_trade=True
        )
        _open_action_menu(row, action_col, created_name)
        _click_edit_option(page, created_name)
        _wait_for_edit_form_hydrated(page)

        add_read_back = _read_visible_expected_values(page, applied_add)
        add_mismatches = _compare_values(applied_add, add_read_back)
        outcome.add_mismatches = add_mismatches
        if add_mismatches:
            shot = _save_screenshot(page, f"{case.name}_add_revert")
            _record_mismatches(findings, case.name, "ADD", add_mismatches, shot)

        # Now apply Edit updates on every visible editable field in edit_fields.
        applied_edit: dict[str, Any] = {}
        for key, value in case.edit_fields.items():
            if _fill_visible_field(page, key, value):
                applied_edit[key] = value

        _enforce_mock_trade(page)
        if applied_edit:
            _submit_edit_form(page)
            _check_missing_api_keys(
                api_events, "ScalpUpdatescript", applied_edit, case.name, findings
            )

            navigate_to_current_scripts(page, STRATEGY_TAB)
            row = _find_script_row(page, created_name)
            _, _, exec_col, action_col = _dashboard_action_table(page)
            _verify_mock_trade(row, exec_col, created_name)
            _open_action_menu(row, action_col, created_name)
            _click_edit_option(page, created_name)
            _wait_for_edit_form_hydrated(page)

            edit_read_back = _read_visible_expected_values(page, applied_edit)
            edit_mismatches = _compare_values(applied_edit, edit_read_back)
            outcome.edit_mismatches = edit_mismatches
            if edit_mismatches:
                shot = _save_screenshot(page, f"{case.name}_edit_revert")
                _record_mismatches(findings, case.name, "EDIT", edit_mismatches, shot)

        if any(f.case_name == case.name and f.severity in {"HIGH", "MEDIUM"} for f in findings):
            outcome.status = "BUG_FOUND"
        else:
            outcome.status = "PASS"
        return outcome
    except Exception as error:
        outcome.status = "ERROR"
        outcome.error = str(error)
        shot = _save_screenshot(page, f"{case.name}_error")
        findings.append(
            BugFinding(
                severity="HIGH",
                category="FLOW_ERROR",
                case_name=case.name,
                summary=f"Unexpected failure: {error}",
                screenshot=shot,
            )
        )
        return outcome
    finally:
        if created_name and not keep_scripts:
            try:
                delete_script(page, created_name, STRATEGY_TAB)
                outcome.cleaned_up = True
            except Exception as cleanup_error:
                findings.append(
                    BugFinding(
                        severity="MEDIUM",
                        category="CLEANUP_FAILED",
                        case_name=case.name,
                        summary=f"Failed to delete test script {created_name}: {cleanup_error}",
                    )
                )
        detach()


def render_markdown_report(
    outcomes: list[CaseOutcome],
    findings: list[BugFinding],
    generated_at: str,
) -> str:
    lines = [
        "# Scalping Bug Hunter Report",
        "",
        f"- Generated (UTC): `{generated_at}`",
        f"- Cases run: **{len(outcomes)}**",
        f"- Findings: **{len(findings)}** "
        f"(HIGH: {sum(f.severity == 'HIGH' for f in findings)}, "
        f"MEDIUM: {sum(f.severity == 'MEDIUM' for f in findings)}, "
        f"LOW: {sum(f.severity == 'LOW' for f in findings)})",
        "",
        "## Case Summary",
        "",
        "| Case | Target Selection | Side | Status | Script | Add Mismatches | Edit Mismatches | Cleaned Up |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for o in outcomes:
        lines.append(
            f"| `{o.name}` | {o.target_selection} | {o.trade_side} | **{o.status}** | "
            f"`{o.unique_name or '-'}` | {len(o.add_mismatches)} | {len(o.edit_mismatches)} | "
            f"{'Yes' if o.cleaned_up else 'No'} |"
        )

    lines.extend(["", "## Findings", ""])
    if not findings:
        lines.append("No bugs or anomalies detected.")
    else:
        for index, f in enumerate(findings, start=1):
            extra = []
            if f.field:
                extra.append(f"field=`{f.field}`")
            if f.endpoint:
                extra.append(f"endpoint=`{f.endpoint}`")
            if f.status_code is not None:
                extra.append(f"http={f.status_code}")
            suffix = f" ({', '.join(extra)})" if extra else ""
            lines.append(
                f"{index}. **[{f.severity}] `{f.category}`** in `{f.case_name}`{suffix}: {f.summary}"
            )
            if f.screenshot:
                lines.append(f"   - Screenshot: `{f.screenshot}`")
    return "\n".join(lines) + "\n"


def write_reports(outcomes: list[CaseOutcome], findings: list[BugFinding]) -> tuple[Path, Path]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).isoformat()
    payload = {
        "generated_at_utc": generated_at,
        "strategy_tab": STRATEGY_TAB,
        "outcomes": [asdict(item) for item in outcomes],
        "findings": [asdict(item) for item in findings],
    }
    REPORT_JSON_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    markdown = render_markdown_report(outcomes, findings, generated_at)
    REPORT_MD_PATH.write_text(markdown, encoding="utf-8")
    return REPORT_JSON_PATH, REPORT_MD_PATH


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Run a Mock Trade-only Scalping dropdown matrix (Add -> Verify -> "
            "Edit -> Verify -> Delete) to catch UI, validation, API, and "
            "silent-revert bugs."
        )
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Run a smaller core subset of cases (Fixed Target, Entry Wise Target, Single).",
    )
    parser.add_argument(
        "--probe-validation",
        action="store_true",
        help="Also run negative/boundary cases expecting rejection.",
    )
    parser.add_argument(
        "--keep-scripts",
        action="store_true",
        help="Do not auto-delete the temporary Mock Trade scripts after testing.",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Launch Chromium in visible mode.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the planned test cases without logging in or modifying anything.",
    )
    args = parser.parse_args()

    cases = build_default_cases(
        quick=args.quick,
        probe_validation=args.probe_validation,
    )
    if args.dry_run:
        print(f"Planned {len(cases)} Mock Trade Scalping bug-hunter case(s):")
        for idx, case in enumerate(cases, start=1):
            kind = "VALIDATION" if case.expect_add_rejected else "LIFECYCLE"
            print(
                f"  {idx}. [{kind}] {case.name}: {case.target_selection} / "
                f"{case.trade_side} / {case.expiry_type} / {case.measurement_type} / "
                f"{case.exit_day}"
            )
        return

    from playwright.sync_api import sync_playwright

    from login import login

    outcomes: list[CaseOutcome] = []
    findings: list[BugFinding] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headed)
        page = browser.new_page()
        try:
            login(page)
            for case in cases:
                print(f"\n=== Running case: {case.name} ===")
                outcome = run_case(
                    page,
                    case,
                    findings=findings,
                    keep_scripts=args.keep_scripts,
                )
                outcomes.append(outcome)
                print(f"=== Result: {outcome.status} ({outcome.unique_name or '-'}) ===")
        finally:
            browser.close()

    json_path, md_path = write_reports(outcomes, findings)
    print(f"\nJSON report: {json_path}")
    print(f"Markdown report: {md_path}")
    print(f"Total findings: {len(findings)}")


if __name__ == "__main__":
    main()
