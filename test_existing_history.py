import sys
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

from continue_script import _dashboard_table, _find_script_row
from csv_store import store_history_csv
from generate_history import (
    _is_expected_no_data_response,
    generate_history,
)
from login import login
from llm import analyze_csv
from navigation import navigate_to_current_scripts
from settings import APP_DIR, IMAGES_DIR, SELECTED_MODEL, STRATEGY_TAB, TARGET_OFFSET


UNIQUE_NAME = "ANG_BANKNIFTY_mly_Ft_042128"
HISTORY_CSV_PATH = APP_DIR / "existing_history_ANG_BANKNIFTY_mly_Ft_042128.csv"
ANALYSIS_REPORT_PATH = APP_DIR / (
    "existing_history_ANG_BANKNIFTY_mly_Ft_042128_gemini_analysis.txt"
)
BEFORE_GENERATION_SCREENSHOT = IMAGES_DIR / "existing_history_before_generation.png"
AFTER_GENERATION_SCREENSHOT = IMAGES_DIR / "existing_history_after_generation.png"
FAILURE_SCREENSHOT = IMAGES_DIR / "existing_history_failure.png"


def _verify_existing_script(page) -> None:
    navigate_to_current_scripts(page, STRATEGY_TAB)
    row = _find_script_row(page, UNIQUE_NAME)
    _, name_column, execution_column = _dashboard_table(page)
    cells = row.locator("td")
    if cells.count() <= max(name_column, execution_column):
        raise AssertionError(
            f"Dashboard row for {UNIQUE_NAME} is missing identity or execution data."
        )

    actual_name = cells.nth(name_column).inner_text().strip()
    execution_mode = cells.nth(execution_column).inner_text().strip()
    if actual_name != UNIQUE_NAME:
        raise AssertionError(
            f"Exact script identity mismatch: expected {UNIQUE_NAME!r}, "
            f"found {actual_name!r}."
        )
    if execution_mode.casefold() != "mock trade":
        raise AssertionError(
            f"Refusing to generate history for {UNIQUE_NAME}: "
            f"Trade Execution is {execution_mode!r}, not 'Mock Trade'."
        )

    print(f"Verified existing script: {actual_name} ({execution_mode})")


def run_existing_history_test() -> bool:
    browser = None
    page = None
    result_message = None
    passed = False

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            login(page)
            _verify_existing_script(page)
            page.screenshot(
                path=str(BEFORE_GENERATION_SCREENSHOT),
                full_page=True,
            )

            history = generate_history(
                page,
                SELECTED_MODEL,
                UNIQUE_NAME,
                date.today() - timedelta(days=1),
                date.today(),
            )

            if history.records:
                matching_records = [
                    record
                    for record in history.records
                    if record.get("GroupN", "").strip() == UNIQUE_NAME
                ]
                if not matching_records:
                    raise AssertionError(
                        f"History returned {len(history.records)} trade row(s), "
                        f"but none matched GroupN == {UNIQUE_NAME!r}."
                    )
                store_history_csv(
                    HISTORY_CSV_PATH,
                    history.headers,
                    matching_records,
                )
                analyze_csv(
                    HISTORY_CSV_PATH,
                    ANALYSIS_REPORT_PATH,
                    target_offset=TARGET_OFFSET,
                )
                result_message = (
                    f"PASS — HISTORY AVAILABLE: found {len(matching_records)} "
                    f"matching trade row(s) for {UNIQUE_NAME}; saved CSV to "
                    f"{HISTORY_CSV_PATH} and Gemini report to "
                    f"{ANALYSIS_REPORT_PATH}."
                )
                passed = True
            elif _is_expected_no_data_response(history.no_records_message):
                result_message = (
                    f"PASS — NO DATA: {history.no_records_message.strip()}"
                )
                passed = True
            else:
                raise AssertionError(
                    "History generation returned neither matching trades nor "
                    "the expected No Record Found response. "
                    f"Application response: {history.no_records_message!r}"
                )

            page.screenshot(
                path=str(AFTER_GENERATION_SCREENSHOT),
                full_page=True,
            )
        except Exception as error:
            result_message = (
                f"FAIL: Existing-script history check failed for "
                f"{UNIQUE_NAME}: {error}"
            )
            if page is not None:
                try:
                    page.screenshot(
                        path=str(FAILURE_SCREENSHOT),
                        full_page=True,
                    )
                    print(f"Failure screenshot: {FAILURE_SCREENSHOT}")
                except Exception as screenshot_error:
                    print(f"Could not capture failure screenshot: {screenshot_error}")
        finally:
            if browser is not None:
                try:
                    browser.close()
                except Exception as close_error:
                    result_message = f"FAIL: Browser cleanup failed: {close_error}"
                    passed = False

    print(result_message or "FAIL: Existing-script history check ended unexpectedly.")
    return passed


if __name__ == "__main__":
    sys.exit(0 if run_existing_history_test() else 1)
