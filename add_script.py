import re
from decimal import Decimal

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import expect

from continue_script import _dashboard_table, _find_script_row, _verify_mock_trade
from navigation import DASHBOARD_URL, navigate_to_current_scripts, open_add_script_form
from settings import IMAGES_DIR, STRATEGY_TAB


def _unique_visible(locator, description: str):
    expect(locator).to_have_count(1, timeout=10000)
    expect(locator).to_be_visible(timeout=10000)
    return locator


def _select_value(page, selector: str, value: str, description: str) -> None:
    field = _unique_visible(page.locator(selector), description)
    expect(field).to_be_enabled(timeout=10000)
    field.select_option(value)
    selected_value = field.input_value().strip()
    if selected_value != value:
        raise AssertionError(
            f"Could not select {value!r} for {description}; "
            f"the form reports {selected_value!r}."
        )


def _set_scalping_form(page, trade_side: str, target_offset: Decimal) -> str:
    expiry_controls = page.locator(".react-select__control")
    expect(expiry_controls).to_have_count(4, timeout=10000)
    expiry_control = expiry_controls.nth(3)
    expect(expiry_control).to_be_visible(timeout=10000)
    expiry_control.click()
    page.keyboard.type("Monthly")
    monthly_option = _unique_visible(
        page.get_by_role("option", name="Monthly", exact=True),
        "Monthly expiry option",
    )
    monthly_option.click()
    expect(expiry_control).to_contain_text("Monthly")

    _select_value(page, "#ttype", trade_side, "Transaction Type")
    _select_value(page, "#tstype", "Point", "Measurement Type")
    _select_value(page, "#targetselection", "Fixed Target", "Target Selection")

    target_input = _unique_visible(
        page.locator("#bookingvalue"),
        "Fixed Target input",
    )
    target_input.fill(str(target_offset))
    if target_input.input_value().strip() != str(target_offset):
        raise AssertionError(f"Target offset was not set to {target_offset}.")

    # Mock Trade is required; the automation never selects Live Trade.
    execution_mode = _unique_visible(
        page.locator("#tradeexecution"),
        "Trade Execution selector",
    )
    execution_mode.select_option(label="Mock Trade")
    if execution_mode.input_value().strip().casefold() != "mock trade":
        raise AssertionError(
            "Refusing to submit: Trade Execution is not set to 'Mock Trade'."
        )

    unique_name_input = _unique_visible(
        page.get_by_role("textbox", name="Enter Unique Name", exact=True),
        "generated script unique-name input",
    )
    unique_name = unique_name_input.input_value().strip()
    if not unique_name:
        raise AssertionError("The form did not generate a script unique name.")
    print("Script unique name:", unique_name)
    return unique_name


def _dismiss_result_dialog(page) -> None:
    result_dialog = page.locator(".swal2-popup:visible")
    if result_dialog.count() == 0:
        return
    if result_dialog.count() != 1:
        raise AssertionError(
            f"Expected at most one app response dialog; found "
            f"{result_dialog.count()}."
        )

    try:
        print("App response:", result_dialog.inner_text())
    except PlaywrightError:
        # Auto-closing success modals can detach while reading text.
        return

    confirmation_button = result_dialog.get_by_role(
        "button",
        name=re.compile(r"^(OK|Close|Done)$", re.I),
    )
    if confirmation_button.count() == 0:
        return
    try:
        confirmation_button.first.click(timeout=2000)
    except (PlaywrightTimeoutError, PlaywrightError):
        # SweetAlert2 "Script Added !" popups auto-dismiss and detach mid-click.
        return
    try:
        expect(result_dialog).to_be_hidden(timeout=10000)
    except AssertionError:
        pass


def _capture_failure(page, error: Exception) -> None:
    print(f"add_script failed: {error}")
    print(f"Current URL: {page.url}")
    try:
        IMAGES_DIR.mkdir(parents=True, exist_ok=True)
        screenshot_path = IMAGES_DIR / "add_script_failure.png"
        page.screenshot(path=str(screenshot_path), full_page=True)
        print(f"Failure screenshot: {screenshot_path}")
    except Exception as screenshot_error:
        print(f"Could not capture add-script failure screenshot: {screenshot_error}")


def add_script(
    page,
    trade_side: str,
    target_offset: Decimal,
    strategy_name: str = STRATEGY_TAB,
) -> str:
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    try:
        open_add_script_form(page, strategy_name)
        if strategy_name != "Scalping Bot":
            raise NotImplementedError(
                f"The existing BUY/target-offset creation workflow is specific "
                f"to 'Scalping Bot'; refusing to submit the "
                f"{strategy_name!r} form without strategy-specific field "
                "mappings. No script was created."
            )

        unique_name = _set_scalping_form(page, trade_side, target_offset)
        add_button = _unique_visible(
            page.get_by_role("button", name="Add", exact=True),
            "script form Add button",
        )
        add_button.click()

        expect(page).to_have_url(DASHBOARD_URL, timeout=15000)
        _dismiss_result_dialog(page)
        navigate_to_current_scripts(page, strategy_name)
        expect(page.get_by_text(unique_name, exact=True)).to_be_visible(timeout=30000)

        row = _find_script_row(page, unique_name)
        _, _, trade_execution_column = _dashboard_table(page)
        _verify_mock_trade(row, trade_execution_column, unique_name)

        page.screenshot(
            path=str(IMAGES_DIR / "after_script_submit.png"),
            full_page=True,
        )
        print("Script found on Current Script page:", unique_name)
        print("Added Mock Trade script:", unique_name)
        return unique_name
    except Exception as error:
        _capture_failure(page, error)
        raise
