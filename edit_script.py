import argparse
import re
from dataclasses import dataclass, field
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import expect

from continue_script import _confirm_action, _find_script_row, _verify_mock_trade
from delete_script import (
    _dashboard_action_table,
    _ensure_discontinue_state,
    _open_action_menu,
)
from navigation import navigate_to_current_scripts
from settings import IMAGES_DIR, STRATEGY_TAB, wait_after_script_action


EDIT_URL = re.compile(r".*/#/user/newscript/scalping/.+$")
DASHBOARD_URL = re.compile(r".*/#/user/dashboard/?(?:\?.*)?$")
EDIT_MENU_ITEM_SELECTOR = 'li:has(svg.lucide-pencil-line):has-text("Edit")'
CONTINUE_BUTTON_PATTERN = re.compile(r"^Continue$", re.I)
DISCONTINUE_BUTTON_PATTERN = re.compile(r"^Discontinue$", re.I)
OK_DISMISS_PATTERN = re.compile(r"^(OK|Close|Done)$", re.I)

ALL_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")

EDITABLE_TEXT_FIELDS: dict[str, str] = {
    "firsttradelowerprice": "#firsttradelowerprice",
    "firsttradehigherprice": "#firsttradehigherprice",
    "reentryvalue": "#reentryvalue",
    "bookingvalue": "#bookingvalue",
    "lowerrange": "#lowerrange",
    "higherrange": "#higherrange",
    "repeatationcount": "#repeatationcount",
    "profit": "#profit",
    "loss": "#loss",
    "lot": "#lot",
    "tradecount": "#tradecount",
    "stepup": "#stepup",
    "incrementvalue": "#incrementvalue",
}

EDITABLE_SELECT_FIELDS: dict[str, str] = {
    "tstype": "#tstype",
    "holdexit": "#holdexit",
    "incrementtype": "#incrementtype",
    "exitday": "#exitday",
}

EDITABLE_TIME_FIELDS: dict[str, int] = {
    "entrytime": 0,
    "exittime": 1,
}

READONLY_FIELDS = frozenset(
    {
        "exchange",
        "instrumenttype",
        "symbol",
        "expirytype",
        "targetselection",
        "ttype",
        "group",
    }
)


@dataclass
class EditResult:
    unique_name: str
    updated_values: dict[str, object]
    read_back_values: dict[str, object] = field(default_factory=dict)
    mismatches: dict[str, tuple[object, object]] = field(default_factory=dict)
    continued: bool = False


def _click_edit_option(page, unique_name: str) -> None:
    popup_menu = page.locator('div[style*="z-index: 99999"]').last
    edit_option = popup_menu.locator(EDIT_MENU_ITEM_SELECTOR)
    if edit_option.count() == 0:
        edit_option = page.locator(EDIT_MENU_ITEM_SELECTOR)

    if edit_option.count() == 0 or not edit_option.first.is_visible():
        raise AssertionError(
            f"Edit option is not available in the Action menu for {unique_name}. "
            "On SOPTools, Edit is only shown when the script has a 'Discontinue' "
            "button."
        )

    edit_option.first.click()
    page.wait_for_url(EDIT_URL, timeout=15000)
    page.wait_for_load_state("networkidle")
    expect(page.get_by_role("button", name="Update", exact=True)).to_be_visible(
        timeout=10000
    )


def _validate_updates(updates: dict[str, object]) -> None:
    if not updates:
        raise ValueError("Provide at least one field to update.")

    for key, value in updates.items():
        if key in READONLY_FIELDS:
            raise ValueError(
                f"Field {key!r} is disabled/read-only on the SOPTools Edit form."
            )
        if key == "tradeexecution":
            if str(value).strip().casefold() != "mock trade":
                raise ValueError(
                    "Refusing to change Trade Execution away from 'Mock Trade'."
                )
            continue
        if key == "workingday":
            if not isinstance(value, (list, tuple, set)) or not value:
                raise ValueError("workingday must be a non-empty list of weekday names.")
            invalid = [day for day in value if day not in ALL_WEEKDAYS]
            if invalid:
                raise ValueError(
                    f"Unsupported workingday value(s): {invalid!r}. "
                    f"Expected subset of {list(ALL_WEEKDAYS)!r}."
                )
            continue
        if (
            key not in EDITABLE_TEXT_FIELDS
            and key not in EDITABLE_SELECT_FIELDS
            and key not in EDITABLE_TIME_FIELDS
        ):
            raise ValueError(f"Unknown or unsupported edit field: {key!r}.")


def _read_selected_working_days(page) -> list[str]:
    selected: list[str] = []
    for day in ALL_WEEKDAYS:
        chip = page.locator(f'[aria-label="Remove {day}"]')
        if chip.count() > 0 and chip.first.is_visible():
            selected.append(day)
    return selected


def _set_working_days(page, target_days: list[str]) -> None:
    target_set = set(target_days)
    current_days = _read_selected_working_days(page)

    for day in current_days:
        if day not in target_set:
            remove_chip = page.locator(f'[aria-label="Remove {day}"]').first
            remove_chip.click()

    missing_days = [day for day in target_days if day not in current_days]
    if missing_days:
        combo = page.locator("input#multiSelection").first
        combo.click()
        for day in missing_days:
            page.get_by_role("option", name=day, exact=True).click()
        page.keyboard.press("Escape")


def _apply_updates(page, updates: dict[str, object]) -> None:
    for key, value in updates.items():
        if key == "tradeexecution":
            # Safety invariant: always verify Mock Trade, never switch to Live Trade.
            current = page.locator("#tradeexecution").input_value().strip()
            if current.casefold() != "mock trade":
                raise AssertionError(
                    f"Refusing to edit script with Trade Execution {current!r}."
                )
            continue

        if key in EDITABLE_TEXT_FIELDS:
            field_locator = page.locator(EDITABLE_TEXT_FIELDS[key])
            expect(field_locator).to_be_enabled(timeout=10000)
            field_locator.fill(str(value))
            if field_locator.input_value().strip() != str(value).strip():
                raise AssertionError(
                    f"Failed to set {key} to {value!r}; "
                    f"got {field_locator.input_value()!r}."
                )
        elif key in EDITABLE_SELECT_FIELDS:
            select_locator = page.locator(EDITABLE_SELECT_FIELDS[key])
            expect(select_locator).to_be_enabled(timeout=10000)
            select_locator.select_option(str(value))
            if select_locator.input_value().strip() != str(value).strip():
                raise AssertionError(
                    f"Failed to select {key}={value!r}; "
                    f"got {select_locator.input_value()!r}."
                )
        elif key in EDITABLE_TIME_FIELDS:
            index = EDITABLE_TIME_FIELDS[key]
            time_input = page.locator('input[placeholder="hh:mm:ss"]').nth(index)
            expect(time_input).to_be_enabled(timeout=10000)
            time_input.click()
            time_input.press("Control+a")
            time_input.fill(str(value))
        elif key == "workingday":
            _set_working_days(page, list(value))  # type: ignore[arg-type]


def _read_form_values(page, keys: list[str]) -> dict[str, object]:
    values: dict[str, object] = {}
    for key in keys:
        if key == "tradeexecution":
            values[key] = page.locator("#tradeexecution").input_value().strip()
        elif key in EDITABLE_TEXT_FIELDS:
            values[key] = page.locator(EDITABLE_TEXT_FIELDS[key]).input_value().strip()
        elif key in EDITABLE_SELECT_FIELDS:
            values[key] = page.locator(EDITABLE_SELECT_FIELDS[key]).input_value().strip()
        elif key in EDITABLE_TIME_FIELDS:
            index = EDITABLE_TIME_FIELDS[key]
            values[key] = (
                page.locator('input[placeholder="hh:mm:ss"]').nth(index).input_value().strip()
            )
        elif key == "workingday":
            values[key] = _read_selected_working_days(page)
    return values


def _compare_values(
    expected: dict[str, object], actual: dict[str, object]
) -> dict[str, tuple[object, object]]:
    mismatches: dict[str, tuple[object, object]] = {}
    for key, exp_val in expected.items():
        act_val = actual.get(key)
        if key == "workingday":
            if set(exp_val) != set(act_val or ()):  # type: ignore[arg-type]
                mismatches[key] = (list(exp_val), list(act_val or ()))  # type: ignore[arg-type]
        else:
            if str(exp_val).strip() != str(act_val).strip():
                mismatches[key] = (exp_val, act_val)
    return mismatches


def _submit_edit_form(page) -> None:
    update_button = page.get_by_role("button", name="Update", exact=True)
    expect(update_button).to_be_enabled(timeout=10000)
    update_button.click()

    # The app shows an auto-dismissing SweetAlert2 popup ("Script Added !" /
    # "Script is successfully Updated") and navigates back to the dashboard.
    page.wait_for_timeout(500)
    dialog = page.locator(".swal2-popup:visible")
    if dialog.count() > 0 and dialog.first.is_visible():
        print("Update response:", dialog.first.inner_text())
        dismiss_button = dialog.first.get_by_role(
            "button", name=OK_DISMISS_PATTERN
        ).first
        if dismiss_button.count() > 0 and dismiss_button.is_visible():
            try:
                dismiss_button.click(timeout=2000)
            except PlaywrightTimeoutError:
                pass

    page.wait_for_url(DASHBOARD_URL, timeout=15000)
    page.wait_for_load_state("networkidle")
    wait_after_script_action(page, "update")


def _continue_row_after_edit(
    page,
    unique_name: str,
    strategy_name: str,
    *,
    verify_mock_trade: bool,
) -> None:
    navigate_to_current_scripts(page, strategy_name)
    row = _find_script_row(page, unique_name)
    _, _, trade_execution_column, _ = _dashboard_action_table(page)

    if verify_mock_trade:
        _verify_mock_trade(row, trade_execution_column, unique_name)

    discontinue_button = row.get_by_role("button", name=DISCONTINUE_BUTTON_PATTERN)
    continue_button = row.get_by_role("button", name=CONTINUE_BUTTON_PATTERN)
    has_discontinue = discontinue_button.count() == 1
    has_continue = continue_button.count() == 1

    if has_discontinue and not has_continue:
        _verify_mock_trade(row, trade_execution_column, unique_name)
        print(f"Clicking Discontinue to activate (Continue) {unique_name}.")
        discontinue_button.click()
        _confirm_action(page)
        wait_after_script_action(page, "continue")

        row = _find_script_row(page, unique_name)
        if verify_mock_trade:
            _verify_mock_trade(row, trade_execution_column, unique_name)
        continue_button = row.get_by_role("button", name=CONTINUE_BUTTON_PATTERN)
        expect(continue_button).to_be_visible(timeout=30000)
        print(f"Verified {unique_name} now shows Continue.")
    elif has_continue and not has_discontinue:
        print(f"{unique_name} already shows Continue.")
    else:
        raise AssertionError(
            f"Expected exactly one Discontinue or Continue button for "
            f"{unique_name}."
        )


def edit_script(
    page,
    unique_name: str,
    updates: dict[str, object],
    strategy_name: str = STRATEGY_TAB,
    *,
    verify_mock_trade: bool = True,
    switch_to_discontinue: bool = True,
    verify_persistence: bool = True,
    strict_verify: bool = False,
    continue_after_edit: bool = True,
) -> EditResult:
    if not unique_name or not unique_name.strip():
        raise ValueError("unique_name is required to edit a script.")
    _validate_updates(updates)

    unique_name = unique_name.strip()
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    try:
        navigate_to_current_scripts(page, strategy_name)
        row = _find_script_row(page, unique_name)
        _, _, trade_execution_column, action_column = _dashboard_action_table(page)

        if verify_mock_trade:
            _verify_mock_trade(row, trade_execution_column, unique_name)

        if switch_to_discontinue:
            row = _ensure_discontinue_state(
                page,
                row,
                unique_name,
                trade_execution_column,
                verify_mock_trade=verify_mock_trade,
            )

        _open_action_menu(row, action_column, unique_name)
        _click_edit_option(page, unique_name)

        # Always confirm the form itself is Mock Trade before applying edits.
        form_execution = page.locator("#tradeexecution").input_value().strip()
        if form_execution.casefold() != "mock trade":
            raise AssertionError(
                f"Refusing to edit {unique_name}: form Trade Execution is "
                f"{form_execution!r}, not 'Mock Trade'."
            )

        _apply_updates(page, updates)
        _submit_edit_form(page)

        result = EditResult(unique_name=unique_name, updated_values=dict(updates))

        if verify_persistence:
            navigate_to_current_scripts(page, strategy_name)
            row = _find_script_row(page, unique_name)
            _, _, trade_execution_column, action_column = _dashboard_action_table(page)
            _open_action_menu(row, action_column, unique_name)
            _click_edit_option(page, unique_name)
            result.read_back_values = _read_form_values(page, list(updates.keys()))
            result.mismatches = _compare_values(updates, result.read_back_values)
            if result.mismatches:
                print(
                    f"WARNING: Some edited field(s) did not persist for "
                    f"{unique_name}: {result.mismatches}"
                )
                if strict_verify:
                    raise AssertionError(
                        f"Edited field(s) did not persist for {unique_name}: "
                        f"{result.mismatches}"
                    )
            page.locator('a[href="#/user/dashboard"]').first.click()
            page.wait_for_url(DASHBOARD_URL, timeout=15000)
            page.wait_for_load_state("networkidle")

        if continue_after_edit:
            _continue_row_after_edit(
                page,
                unique_name,
                strategy_name,
                verify_mock_trade=verify_mock_trade,
            )
            result.continued = True

        page.screenshot(
            path=str(IMAGES_DIR / "after_script_edit.png"),
            full_page=True,
        )
        print(f"Edited script: {unique_name}")
        return result
    except Exception as error:
        print(f"edit_script failed for {unique_name}: {error}")
        print(f"Current URL: {page.url}")
        try:
            page.screenshot(
                path=str(IMAGES_DIR / "edit_script_failure.png"),
                full_page=True,
            )
            print("Failure screenshot: edit_script_failure.png")
        except Exception as screenshot_error:
            print(f"Could not capture failure screenshot: {screenshot_error}")
        raise


def _parse_set_pairs(pairs: list[str]) -> dict[str, object]:
    updates: dict[str, object] = {}
    for pair in pairs:
        if "=" not in pair:
            raise ValueError(f"Expected KEY=VALUE for --set, got {pair!r}.")
        key, value = pair.split("=", 1)
        updates[key.strip()] = value.strip()
    return updates


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Edit a Mock Trade Scalping script on SOPTools Dashboard."
    )
    parser.add_argument("unique_name", help="Exact Unique Name of the script.")
    parser.add_argument(
        "--set",
        dest="set_pairs",
        action="append",
        default=[],
        help="Field update in KEY=VALUE format (repeatable).",
    )
    parser.add_argument(
        "--days",
        help="Comma-separated Working Day list (e.g. Monday,Tuesday,Wednesday,Thursday,Friday).",
    )
    parser.add_argument(
        "--strategy",
        default=STRATEGY_TAB,
        help=f"Dashboard bot tab name (default: {STRATEGY_TAB!r}).",
    )
    parser.add_argument(
        "--no-continue",
        action="store_true",
        help="Leave the script in Discontinue state after editing.",
    )
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="Skip re-opening Edit to verify persisted values.",
    )
    parser.add_argument(
        "--strict-verify",
        action="store_true",
        help="Fail with AssertionError if any field reverts after update.",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Run Chromium in visible (non-headless) mode.",
    )
    args = parser.parse_args()

    updates = _parse_set_pairs(args.set_pairs)
    if args.days:
        updates["workingday"] = [day.strip() for day in args.days.split(",") if day.strip()]

    from playwright.sync_api import sync_playwright

    from login import login

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headed)
        page = browser.new_page()
        try:
            login(page)
            result = edit_script(
                page,
                args.unique_name,
                updates,
                strategy_name=args.strategy,
                verify_persistence=not args.no_verify,
                strict_verify=args.strict_verify,
                continue_after_edit=not args.no_continue,
            )
            print("Mismatches:", result.mismatches)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
