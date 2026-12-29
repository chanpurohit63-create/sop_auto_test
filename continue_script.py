import re
from playwright.sync_api import expect
from navigation import navigate_to_current_scripts
from settings import IMAGES_DIR, STRATEGY_TAB, wait_after_script_action
def _dashboard_table(page):
    for table in page.locator("table").all():
        headers = [
            header.strip().casefold()
            for header in table.locator("thead th").all_inner_texts()
        ]
        if "unique name" in headers and "trade execution" in headers:
            return (
                table,
                headers.index("unique name"),
                headers.index("trade execution"),
            )

    raise AssertionError(
        "Could not find the dashboard table with Unique Name and Trade Execution columns."
    )


def _find_script_row(page, unique_name):
    for _ in range(101):
        table, name_column, _ = _dashboard_table(page)
        for row in table.locator("tbody tr").all():
            cells = row.locator("td")
            if cells.count() > name_column:    
                row_name = cells.nth(name_column).inner_text().strip()
                if row_name == unique_name:
                    return row

        next_page = page.get_by_role("button", name="Next Page")
        if next_page.count() == 0 or next_page.is_disabled():
            break
        next_page.click()
        page.wait_for_timeout(300)

    raise AssertionError(
        f"Could not find exact script {unique_name} on the dashboard."
    )


def _confirm_action(page) -> None:
    confirmation = page.locator(".swal2-popup:visible")
    expect(confirmation).to_have_count(1, timeout=10000)
    print("Confirmation dialog:", confirmation.inner_text())
    button = confirmation.locator("button.swal2-confirm:visible")
    expect(button).to_have_count(1, timeout=10000)
    expect(button).to_be_enabled(timeout=10000)
    button.click()
    expect(confirmation).to_be_hidden(timeout=10000)


def _verify_mock_trade(row, trade_execution_column: int, unique_name: str) -> None:
    cells = row.locator("td")
    if cells.count() <= trade_execution_column:
        raise AssertionError(
            f"Row for {unique_name} does not contain the Trade Execution cell."
        )

    execution_mode = cells.nth(trade_execution_column).inner_text().strip()
    if execution_mode.casefold() != "mock trade":
        raise AssertionError(
            f"Refusing to change {unique_name}: Trade Execution is "
            f"{execution_mode!r}, not 'Mock Trade'."
        )
    print(f"Verified {unique_name} uses {execution_mode}.")


def continue_script(
    page,
    unique_name: str,
    wait_seconds: int,
    strategy_name: str = STRATEGY_TAB,
) -> None:
    try:
        navigate_to_current_scripts(page, strategy_name)
        row = _find_script_row(page, unique_name)
        _, _, trade_execution_column = _dashboard_table(page)
        _verify_mock_trade(row, trade_execution_column, unique_name)

        discontinue_button = row.get_by_role(
            "button", name=re.compile(r"^Discontinue$", re.I)
        )
        continue_button = row.get_by_role(
            "button", name=re.compile(r"^Continue$", re.I)
        )
        has_discontinue = discontinue_button.count() == 1
        has_continue = continue_button.count() == 1

        if has_discontinue and not has_continue:
            print(f"Verified exact row for {unique_name}; clicking Discontinue.")
            discontinue_button.click()
            _confirm_action(page)
            wait_after_script_action(page, "continue")

            row = _find_script_row(page, unique_name)
            _, _, trade_execution_column = _dashboard_table(page)
            _verify_mock_trade(row, trade_execution_column, unique_name)
            continue_button = row.get_by_role(
                "button", name=re.compile(r"^Continue$", re.I)
            )
            expect(continue_button).to_be_visible(timeout=30000)
            print(f"Verified {unique_name} now shows Continue.")
        elif has_continue and not has_discontinue:
            print(f"{unique_name} already shows Continue; no click performed.")
        else:
            raise AssertionError(
                f"Expected exactly one Discontinue or Continue button for "
                f"{unique_name}; found {discontinue_button.count()} Discontinue "
                f"and {continue_button.count()} Continue buttons."
            )

        print(f"Waiting {wait_seconds} seconds for Mock Trade history.")
        page.wait_for_timeout(wait_seconds * 1000)
    except Exception as error:
        print(f"continue_script failed for {unique_name}: {error}")
        print(f"Current URL: {page.url}")
        try:
            table, _, _ = _dashboard_table(page)
            print(
                "Visible dashboard rows:",
                table.locator("tbody tr").all_text_contents(),
            )
        except Exception as diagnostic_error:
            print(f"Could not collect dashboard row diagnostics: {diagnostic_error}")
        try:
            page.screenshot(
                path=str(IMAGES_DIR / "continue_script_failure.png"),
                full_page=True,
            )
            print("Failure screenshot: continue_script_failure.png")
        except Exception as screenshot_error:
            print(f"Could not capture failure screenshot: {screenshot_error}")
        raise


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright

    from login import login

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        try:
            login(page)
            continue_script(page, "ANG_BANKNIFTY_mly_Ft_113704", wait_seconds=0)
        finally:
            browser.close()
