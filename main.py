from datetime import date, timedelta
from playwright.sync_api import sync_playwright
from add_script import add_script
from continue_script import continue_script
from csv_store import store_history_csv, write_status
from delete_script import delete_script
from generate_history import (
    _is_expected_no_data_response,
    generate_history,
    validate_target,
)
from llm import analyze_csv
from login import login
from settings import (
    ACTIVATION_WAIT_SECONDS,
    DELETE_SCRIPT_AFTER_RUN,
    HISTORY_CSV_PATH,
    HISTORY_STATUS_PATH,
    SELECTED_MODEL,
    STRATEGY_TAB,
    TARGET_OFFSET,
    TRADE_SIDE,
)
def main() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        try:
            login(page)
            unique_name = add_script(
                page,
                TRADE_SIDE,
                TARGET_OFFSET,
                strategy_name=STRATEGY_TAB,
            )
            continue_script(
                page,
                unique_name,
                ACTIVATION_WAIT_SECONDS,
                strategy_name=STRATEGY_TAB,
            )

            history = generate_history(
                page,
                SELECTED_MODEL,
                unique_name,
                date.today() - timedelta(days=1),
                date.today(),
            )
            if not history.records:
                if not _is_expected_no_data_response(history.no_records_message):
                    raise AssertionError(
                        "History generation returned no records with an "
                        f"unexpected response: {history.no_records_message!r}"
                    )
                deleted_line = ""
                if DELETE_SCRIPT_AFTER_RUN:
                    delete_script(page, unique_name, STRATEGY_TAB)
                    deleted_line = f"Deleted script: {unique_name}\n"
                status = (
                    f"Model: {SELECTED_MODEL}\n"
                    f"New script: {unique_name}\n"
                    "History generation: PASS — NO DATA\n"
                    f"Selected history rows: {history.selected_row_count}\n"
                    f"App response: {history.no_records_message}\n"
                    "CSV export: skipped because no generated trade rows were returned.\n"
                    f"{deleted_line}"
                )
                write_status(HISTORY_STATUS_PATH, status)
                print(status)
                return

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

            store_history_csv(
                HISTORY_CSV_PATH,
                history.headers,
                script_records,
            )
            validation = validate_target(
                script_records,
                unique_name,
                TRADE_SIDE,
                TARGET_OFFSET,
            )
            analyze_csv(HISTORY_CSV_PATH, target_offset=TARGET_OFFSET)
            deleted_line = ""
            if DELETE_SCRIPT_AFTER_RUN:
                delete_script(page, unique_name, STRATEGY_TAB)
                deleted_line = f"Deleted script: {unique_name}\n"
            status = (
                f"Model: {SELECTED_MODEL}\n"
                f"New script: {unique_name}\n"
                f"Selected history rows: {history.selected_row_count}\n"
                f"Generated trade rows: {len(script_records)}\n"
                f"CSV: {HISTORY_CSV_PATH}\n"
                f"{validation}"
                f"Gemini analysis: gemini_analysis.txt\n"
                f"{deleted_line}"
            )
            write_status(HISTORY_STATUS_PATH, status)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
