import datetime
import os
import re

import pytest
from playwright.sync_api import sync_playwright, expect

from settings import IMAGES_DIR


@pytest.mark.skipif(
    os.environ.get("SOPTOOLS_ENABLE_LIVE_MOCK_TRADE") != "1",
    reason="Live Mock Trade test requires explicit SOPTOOLS_ENABLE_LIVE_MOCK_TRADE=1 authorization.",
)
def test_sc004_optidx_nifty_scalping():
    with sync_playwright() as p:
        # 1. Launch Browser
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()

        try:
            # ----------------------------------------------------
            # STEP 1: Preconditions & Navigation
            # ----------------------------------------------------
            page.goto("https://soptools.tradestreet.in/#/login")
            page.fill('input[name="username"]', "Angel")
            page.fill('input[name="password"]', "Angel@123")
            page.get_by_role("button", name="Sign In").click()

            expect(page).to_have_url(
                re.compile(r".*/#/user/dashboard/?(?:\?.*)?$"),
                timeout=30000,
            )
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(4000)

            # Open Add Script - Scalping
            page.locator("button:has-text('Add Script')").first.click()
            page.wait_for_timeout(1000)
            warning = page.locator(".swal2-popup")
            if warning.is_visible():
                page.screenshot(
                    path=str(IMAGES_DIR / "sc004_add_script_open.png"),
                    full_page=True,
                )
                raise AssertionError(f"Add Script unavailable: {warning.inner_text()}")

            # Unique Name logic for SC-004
            timestamp_id = datetime.datetime.now().strftime("%H%M%S")
            unique_name = f"IND_NIFTY_mly_Ewt_{timestamp_id}"

            # ----------------------------------------------------
            # STEP 2 & 3: Fill Symbol Selection & Form Fields
            # ----------------------------------------------------
            # 1. Exchange -> NFO
            page.get_by_role("combobox").nth(0).click()
            page.get_by_role("option", name="NFO", exact=True).click()

            # 2. Instrument -> OPTIDX
            page.get_by_role("combobox").nth(1).click()
            page.get_by_role("option", name="OPTIDX", exact=True).click()

            # 3. Symbol -> NIFTY
            page.get_by_role("combobox").nth(2).click()
            page.get_by_role("option", name="NIFTY", exact=True).click()

            # 4. Expiry Type -> Monthly
            expiry_input = page.get_by_role("combobox").nth(3)
            expiry_input.click()
            page.keyboard.type("Monthly")
            page.get_by_role("option", name="Monthly", exact=True).click()
            expect(page.locator(".react-select__control").nth(3)).to_contain_text("Monthly")
            page.wait_for_timeout(1500)

            # 5. Option Type -> CE (With wait for stability)
            option_type = page.get_by_role("combobox").nth(4)
            option_type.wait_for(state="visible", timeout=5000)
            option_type.click()
            page.get_by_role("option", name="CE", exact=True).click()
            page.wait_for_timeout(1000)

            # 6. Select the first numeric strike currently offered by the app.
            strike_input = page.get_by_role("combobox").nth(5)
            strike_input.wait_for(state="visible", timeout=10000)
            strike_input.click()
            strike_options = page.get_by_role("option").all()
            strike_option = next(
                (
                    option
                    for option in strike_options
                    if re.fullmatch(r"\d+", option.inner_text().strip())
                ),
                None,
            )
            if strike_option is None:
                strike_input.press("Escape")
                raise AssertionError("No numeric NIFTY strikes are currently available.")
            selected_strike = strike_option.inner_text().strip()
            print(
                "Available NIFTY strikes:",
                [
                    option.inner_text().strip()
                    for option in strike_options
                    if re.fullmatch(r"\d+", option.inner_text().strip())
                ],
            )
            print(f"Selecting available NIFTY strike: {selected_strike}")
            strike_option.click()
            page.wait_for_timeout(1000)

            # 7. Native Select Fields (Position Type, Transaction Type, etc.)
            page.select_option("#FixedSM", "Multiple")          # Position Type
            page.select_option("#TType", "BUY")                # Transaction Type (BUY)
            page.select_option("#TStype", "Point")              # Measurement Type
            page.select_option("#Targetselection", "Entry Wise Target") # Target Type

            # Target Value -> 20 Points
            target_input = page.locator("input[name='target']").first
            if target_input.is_visible():
                target_input.fill("20")

            page.select_option("#HoldExit", "Hold")
            page.select_option("#ExitDay", "Intraday")
            page.select_option("#Trade_Execution", label="Mock Trade")

            # Unique Name Input
            unique_name_input = page.locator("input[name='unique_name']").first
            if unique_name_input.is_visible():
                unique_name_input.fill(unique_name)

            # ----------------------------------------------------
            # STEP 4: Submit Form
            # ----------------------------------------------------
            unexpected_dialog = page.locator(".swal2-popup")
            if unexpected_dialog.is_visible():
                raise AssertionError(
                    f"Unexpected dialog before submit: {unexpected_dialog.inner_text()}"
                )
            page.get_by_role("button", name="Add", exact=True).click()
            page.wait_for_timeout(3000)

            print("Test Case SC-004 Form Submitted Successfully.")
            page.screenshot(
                path=str(IMAGES_DIR / "sc004_after_submit.png"),
                full_page=True,
            )

        finally:
            browser.close()


if __name__ == "__main__":
    test_sc004_optidx_nifty_scalping()