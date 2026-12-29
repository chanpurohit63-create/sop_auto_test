import argparse
import re
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import expect

from continue_script import _confirm_action, _find_script_row, _verify_mock_trade
from navigation import (
    _click_dashboard_menu,
    _select_current_script_tab,
    _select_strategy_tab,
    navigate_to_current_scripts,
)
from settings import IMAGES_DIR, STRATEGY_TAB, wait_after_script_action


CONTINUE_BUTTON_PATTERN = re.compile(r"^Continue$", re.I)
DISCONTINUE_BUTTON_PATTERN = re.compile(r"^Discontinue$", re.I)
ACTION_MENU_BUTTON_SELECTOR = "button:has(svg.lucide-ellipsis-vertical)"
DELETE_MENU_ITEM_SELECTOR = 'li:has(svg.lucide-trash2):has-text("Delete")'
CONFIRM_YES_PATTERN = re.compile(r"^Yes$", re.I)
OK_DISMISS_PATTERN = re.compile(r"^(OK|Close|Done)$", re.I)


def _dashboard_action_table(page):
    for table in page.locator("table").all():
        headers = [
            header.strip().casefold()
            for header in table.locator("thead th").all_inner_texts()
        ]
        if (
            "unique name" in headers
            and "trade execution" in headers
            and "action" in headers
        ):
            return (
                table,
                headers.index("unique name"),
                headers.index("trade execution"),
                headers.index("action"),
            )

    raise AssertionError(
        "Could not find the dashboard table with Unique Name, Trade Execution, "
        "and Action columns."
    )


def _open_action_menu(row, action_column: int, unique_name: str) -> None:
    cells = row.locator("td")
    if cells.count() <= action_column:
        raise AssertionError(
            f"Row for {unique_name} does not contain the Action cell."
        )

    action_cell = cells.nth(action_column)
    menu_button = action_cell.locator(ACTION_MENU_BUTTON_SELECTOR).first
    if menu_button.count() == 0:
        raise AssertionError(
            f"Could not find the three-dots action menu button for {unique_name}."
        )

    menu_button.scroll_into_view_if_needed()
    expect(menu_button).to_be_visible(timeout=10000)
    menu_button.click()


def _click_delete_option(page, unique_name: str) -> None:
    popup_menu = page.locator('div[style*="z-index: 99999"]').last
    delete_option = popup_menu.locator(DELETE_MENU_ITEM_SELECTOR)
    if delete_option.count() == 0:
        delete_option = page.locator(DELETE_MENU_ITEM_SELECTOR)

    if delete_option.count() == 0 or not delete_option.first.is_visible():
        raise AssertionError(
            f"Delete option is not available in the Action menu for "
            f"{unique_name}. On SOPTools, rows showing 'Continue' only expose "
            "Trade History, Trade Response, and Net P&L; Delete is only shown "
            "when the script has a 'Discontinue' button."
        )

    delete_option.first.click()


def _confirm_delete_popup(page) -> None:
    confirmation = page.locator(".swal2-popup:visible")
    expect(confirmation).to_have_count(1, timeout=10000)
    print("Delete confirmation dialog:", confirmation.inner_text())

    confirm_button = confirmation.locator("button.swal2-confirm:visible")
    expect(confirm_button).to_have_count(1, timeout=10000)
    button_text = confirm_button.inner_text().strip()
    if not CONFIRM_YES_PATTERN.match(button_text):
        raise AssertionError(
            f"Expected confirmation button labeled 'Yes'; found {button_text!r}."
        )
    expect(confirm_button).to_be_enabled(timeout=10000)
    confirm_button.click()

    # The app replaces the confirmation modal with an auto-closing
    # "Deleted Successfully!" modal. Handle both OK-click and auto-dismiss.
    page.wait_for_timeout(500)
    result_dialog = page.locator(".swal2-popup:visible")
    if result_dialog.count() > 0 and result_dialog.first.is_visible():
        dialog_text = result_dialog.first.inner_text()
        print("App response:", dialog_text)
        if "are you sure?" in dialog_text.casefold():
            expect(result_dialog.first).to_be_hidden(timeout=10000)
        else:
            dismiss_button = result_dialog.first.get_by_role(
                "button", name=OK_DISMISS_PATTERN
            ).first
            if dismiss_button.count() > 0 and dismiss_button.is_visible():
                try:
                    dismiss_button.click(timeout=2000)
                except PlaywrightTimeoutError:
                    # Modal can auto-dismiss right before the click lands.
                    pass
            try:
                expect(result_dialog.first).to_be_hidden(timeout=10000)
            except AssertionError:
                pass


def _wait_for_table_data(page, name_column: int, timeout_ms: int = 10000) -> None:
    # Avoid false positives while MUIDataTable is rendering empty skeleton rows.
    deadline_step = 250
    elapsed = 0
    while elapsed < timeout_ms:
        table, _, _, _ = _dashboard_action_table(page)
        rows = table.locator("tbody tr").all()
        if not rows:
            return
        has_text = False
        for row in rows:
            cells = row.locator("td")
            if cells.count() > name_column and cells.nth(name_column).inner_text().strip():
                has_text = True
                break
        if has_text:
            return
        page.wait_for_timeout(deadline_step)
        elapsed += deadline_step


def _script_exists_on_current_tab(page, unique_name: str) -> bool:
    for _ in range(101):
        table, name_column, _, _ = _dashboard_action_table(page)
        for row in table.locator("tbody tr").all():
            cells = row.locator("td")
            if cells.count() > name_column:
                row_name = cells.nth(name_column).inner_text().strip()
                if row_name == unique_name:
                    return True

        next_page = page.get_by_role("button", name="Next Page")
        if next_page.count() == 0 or next_page.is_disabled():
            break
        next_page.click()
        page.wait_for_timeout(300)
    return False


def _assert_script_deleted(
    page,
    unique_name: str,
    strategy_name: str = STRATEGY_TAB,
    *,
    max_attempts: int = 3,
    post_action_wait: int | None = None,
) -> None:
    wait_after_script_action(page, "delete", post_action_wait)
    # Reload because the Dashboard SPA keeps showing the deleted row until re-fetched,
    # and allow brief backend propagation lag after POST /backend/Squareoff.
    for attempt in range(1, max_attempts + 1):
        page.reload(wait_until="networkidle")
        navigate_to_current_scripts(page, strategy_name)
        page.wait_for_load_state("networkidle")
        _, name_column, _, _ = _dashboard_action_table(page)
        _wait_for_table_data(page, name_column)

        if not _script_exists_on_current_tab(page, unique_name):
            return
        if attempt < max_attempts:
            page.wait_for_timeout(1000)

    raise AssertionError(
        f"Script {unique_name} is still present after delete."
    )


def _ensure_discontinue_state(
    page,
    row,
    unique_name: str,
    trade_execution_column: int,
    *,
    verify_mock_trade: bool,
):
    continue_button = row.get_by_role("button", name=CONTINUE_BUTTON_PATTERN)
    discontinue_button = row.get_by_role("button", name=DISCONTINUE_BUTTON_PATTERN)
    has_continue = continue_button.count() == 1
    has_discontinue = discontinue_button.count() == 1

    if has_discontinue and not has_continue:
        return row
    if has_continue and not has_discontinue:
        # Always require Mock Trade before clicking Continue to toggle script state.
        _verify_mock_trade(row, trade_execution_column, unique_name)
        print(
            f"{unique_name} is in 'Continue' state; clicking Continue to switch "
            "it to 'Discontinue' so Delete becomes available."
        )
        continue_button.click()
        _confirm_action(page)
        wait_after_script_action(page, "continue/discontinue")

        row = _find_script_row(page, unique_name)
        if verify_mock_trade:
            _verify_mock_trade(row, trade_execution_column, unique_name)
        discontinue_button = row.get_by_role("button", name=DISCONTINUE_BUTTON_PATTERN)
        expect(discontinue_button).to_be_visible(timeout=30000)
        print(f"Verified {unique_name} now shows Discontinue.")
        return row

    return row


def delete_script(
    page,
    unique_name: str,
    strategy_name: str = STRATEGY_TAB,
    *,
    verify_mock_trade: bool = True,
    switch_to_discontinue: bool = True,
) -> None:
    if not unique_name or not unique_name.strip():
        raise ValueError("unique_name is required to delete a script.")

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
        _click_delete_option(page, unique_name)
        _confirm_delete_popup(page)

        _assert_script_deleted(page, unique_name, strategy_name)
        page.screenshot(
            path=str(IMAGES_DIR / "after_script_delete.png"),
            full_page=True,
        )
        print(f"Deleted script: {unique_name}")
    except Exception as error:
        print(f"delete_script failed for {unique_name}: {error}")
        print(f"Current URL: {page.url}")
        try:
            page.screenshot(
                path=str(IMAGES_DIR / "delete_script_failure.png"),
                full_page=True,
            )
            print("Failure screenshot: delete_script_failure.png")
        except Exception as screenshot_error:
            print(f"Could not capture failure screenshot: {screenshot_error}")
        raise


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Delete a Mock Trade script from SOPTools Dashboard."
    )
    parser.add_argument(
        "unique_name",
        help="Exact Unique Name of the script to delete.",
    )
    parser.add_argument(
        "--strategy",
        default=STRATEGY_TAB,
        help=f"Dashboard bot tab name (default: {STRATEGY_TAB!r}).",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Run Chromium in visible (non-headless) mode.",
    )
    parser.add_argument(
        "--no-switch",
        action="store_true",
        help=(
            "Do not click 'Continue' to switch a script to 'Discontinue' "
            "before deleting."
        ),
    )
    args = parser.parse_args()

    from playwright.sync_api import sync_playwright

    from login import login

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headed)
        page = browser.new_page()
        try:
            login(page)
            delete_script(
                page,
                args.unique_name,
                strategy_name=args.strategy,
                switch_to_discontinue=not args.no_switch,
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
