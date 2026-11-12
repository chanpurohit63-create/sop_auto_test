import sys
from datetime import date, timedelta
from pathlib import Path
from playwright.sync_api import sync_playwright
from add_script import add_script
from continue_script import _dashboard_table, _find_script_row, continue_script
from csv_store import store_history_csv
from generate_history import (
    _is_expected_no_data_response,
    generate_history,
    validate_target,
)
from login import login
from settings import (
    APP_DIR,
    ACTIVATION_WAIT_SECONDS,
    IMAGES_DIR,
    SELECTED_MODEL,
    TARGET_OFFSET,
    TRADE_SIDE,
)
HISTORY_CSV_PATH = APP_DIR / "mock_trade_test_history.csv"
TRANSITION_SCREENSHOT = IMAGES_DIR / "mock_trade_workflow_after_transition.png"
NO_DATA_SCREENSHOT = IMAGES_DIR / "mock_trade_workflow_no_data.png"
FAILURE_SCREENSHOT = IMAGES_DIR / "mock_trade_workflow_failure.png"
def _read_script_status(page, unique_name: str) -> tuple[str, str]:
    row = _find_script_row(page, unique_name)
    _, name_column, execution_column = _dashboard_table(page)
    cells = row.locator("td")
    actual_name = cells.nth(name_column).inner_text().strip()
    execution_mode = cells.nth(execution_column).inner_text().strip()

    if actual_name != unique_name:
        raise AssertionError(
            f"Exact script identity mismatch: expected {unique_name!r}, "
            f"found {actual_name!r}."
        )

    status_buttons = [
        text.strip()
        for text in row.get_by_role("button").all_text_contents()
        if text.strip().casefold() in {"continue", "discontinue"}
    ]
    if len(status_buttons) != 1:
        raise AssertionError(
            f"Expected exactly one status button for {unique_name}; "
            f"found {status_buttons!r}."
        )
    return execution_mode, status_buttons[0]


def run_workflow() -> bool:
    browser = None
    page = None
    unique_name = None
    passed = False
    pass_message = None
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            login(page)

            unique_name = add_script(page, TRADE_SIDE, TARGET_OFFSET)
            execution_mode, button_text = _read_script_status(page, unique_name)
            print(f"Created script: {unique_name}")
            print(f"Execution mode: {execution_mode}")
            print(f"Initial status button: {button_text}")

            if execution_mode.casefold() != "mock trade":
                raise AssertionError(
                    f"Refusing to continue {unique_name}: execution mode is "
                    f"{execution_mode!r}, not 'Mock Trade'."
                )
            if button_text.casefold() != "discontinue":
                raise AssertionError(
                    f"Expected new Mock Trade script to show Discontinue; "
                    f"found {button_text!r}."
                )

            continue_script(page, unique_name, ACTIVATION_WAIT_SECONDS)

            execution_mode, button_text = _read_script_status(page, unique_name)
            print(f"Execution mode after transition: {execution_mode}")
            print(f"Status button after transition: {button_text}")
            page.screenshot(path=str(TRANSITION_SCREENSHOT), full_page=True)
            print(f"Transition screenshot: {TRANSITION_SCREENSHOT}")
            if execution_mode.casefold() != "mock trade":
                raise AssertionError(
                    f"Execution mode changed unexpectedly to {execution_mode!r}."
                )
            if button_text.casefold() != "continue":
                raise AssertionError(
                    f"Expected Continue after transition; found {button_text!r}."
                )

            history = generate_history(
                page,
                SELECTED_MODEL,
                unique_name,
                date.today() - timedelta(days=1),
                date.today(),
            )
            no_data_message = (
                history.no_records_message
                if not history.records
                and _is_expected_no_data_response(history.no_records_message)
                else None
            )

            if no_data_message is not None:
                page.screenshot(path=str(NO_DATA_SCREENSHOT), full_page=True)
                print(f"History response: {no_data_message}")
                print(f"No-data screenshot: {NO_DATA_SCREENSHOT}")
                pass_message = (
                    f"PASS — NO DATA: Mock Trade workflow and status transition "
                    f"succeeded, but no history records were available for "
                    f"{unique_name}."
                )
                passed = True
            else:
                print(
                    f"Generated history rows: {len(history.records)} "
                    f"(selected source rows: {history.selected_row_count})"
                )
                if not history.records:
                    raise AssertionError(
                        "History generation returned no records with an "
                        f"unexpected response: {history.no_records_message!r}"
                    )

                script_records = [
                    record
                    for record in history.records
                    if record.get("GroupN", "").strip() == unique_name
                ]
                if not script_records:
                    raise AssertionError(
                        f"Generated history did not include the new script "
                        f"{unique_name}."
                    )

                validation = validate_target(
                    script_records,
                    unique_name,
                    TRADE_SIDE,
                    TARGET_OFFSET,
                )
                store_history_csv(
                    HISTORY_CSV_PATH,
                    history.headers,
                    script_records,
                )
                print(f"History for {unique_name}:")
                for record in script_records:
                    print(record)
                print(validation, end="")
                print(
                    "Gemini analysis skipped; this test keeps generated trade "
                    "data local."
                )
                pass_message = (
                    f"PASS: created {unique_name}, verified Mock Trade "
                    f"transition, and read {len(script_records)} matching "
                    f"history row(s)."
                )
                passed = True
        except Exception as error:
            print(
                f"FAIL: Mock Trade workflow failed for "
                f"{unique_name or 'new script'}: {error}"
            )
            if page is not None:
                try:
                    page.screenshot(path=str(FAILURE_SCREENSHOT), full_page=True)
                    print(f"Failure screenshot: {FAILURE_SCREENSHOT}")
                except Exception as screenshot_error:
                    print(
                        "Could not capture failure screenshot before browser "
                        f"shutdown: {screenshot_error}"
                    )
        finally:
            if browser is not None:
                try:
                    browser.close()
                except Exception as close_error:
                    print(f"FAIL: Browser cleanup failed: {close_error}")
                    passed = False

    if passed and pass_message is not None:
        print(pass_message)
    return passed


if __name__ == "__main__":
    sys.exit(0 if run_workflow() else 1)
