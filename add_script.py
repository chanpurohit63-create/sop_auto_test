import re
from decimal import Decimal
from playwright.sync_api import expect
from settings import IMAGES_DIR


def add_script(page, trade_side: str, target_offset: Decimal) -> str:
    page.locator("button:has-text('Add Script')").first.click()
    warning = page.locator(".swal2-popup")
    if warning.is_visible():
        raise AssertionError(f"Add Script blocked: {warning.inner_text()}")

    expiry_input = page.get_by_role("combobox").nth(3)
    expiry_input.click()
    page.keyboard.type("Monthly")
    page.get_by_role("option", name="Monthly", exact=True).click()
    expect(page.locator(".react-select__control").nth(3)).to_contain_text("Monthly")

    page.select_option("#TType", trade_side)
    page.select_option("#TStype", "Point")
    page.select_option("#Targetselection", "Fixed Target")
    target_input = page.locator("#Targetvalue")
    target_input.fill(str(target_offset))
    if target_input.input_value() != str(target_offset):
        raise AssertionError(f"Target offset was not set to {target_offset}.")

    # Mock Trade prevents this test flow from enabling real trading.
    page.select_option("#Trade_Execution", label="Mock Trade")

    unique_name_input = page.get_by_role(
        "textbox", name="Enter Unique Name"
    )
    expect(unique_name_input).to_be_visible(timeout=10000)
    unique_name = unique_name_input.input_value().strip()
    if not unique_name:
        raise AssertionError("The form did not generate a script unique name.")
    print("Script unique name:", unique_name)

    page.get_by_role("button", name="Add", exact=True).click()

    page.wait_for_url(
        re.compile(r".*/#/user/dashboard/?(?:\?.*)?$"),
        timeout=15000,
    )
    created_script = page.get_by_text(unique_name, exact=True)
    expect(created_script).to_be_visible(timeout=30000)
    print("Script found on dashboard:", unique_name)

    result_dialog = page.locator(".swal2-popup")
    if result_dialog.is_visible():
        print("App response:", result_dialog.inner_text())
        confirmation_button = result_dialog.get_by_role(
            "button", name=re.compile(r"^(OK|Close|Done)$", re.I)
        ).first
        expect(confirmation_button).to_be_visible(timeout=10000)
        confirmation_button.click()
        expect(result_dialog).to_be_hidden(timeout=10000)

    page.screenshot(path=str(IMAGES_DIR / "after_script_submit.png"), full_page=True)
    print("Added script:", unique_name)
    return unique_name
