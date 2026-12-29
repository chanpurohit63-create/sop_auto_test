import getpass
import os
import re

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import expect

from settings import BASE_URL


CAPTCHA_SELECTOR = (
    'iframe[src*="captcha" i], iframe[title*="captcha" i], '
    'input[name*="captcha" i], input[id*="captcha" i], '
    'input[placeholder*="captcha" i], textarea[placeholder*="captcha" i], '
    'input[aria-label*="captcha" i], [aria-label*="captcha" i], '
    '[title*="captcha" i], [alt*="captcha" i], [data-sitekey], '
    '[class*="captcha" i], [id*="captcha" i], img[alt*="captcha" i], '
    'img[title*="captcha" i]'
)
LOGIN_SUCCESS_URL = re.compile(r".*/#/user/dashboard/?(?:\?.*)?$")


def _captcha_is_visible(page) -> bool:
    captcha_elements = page.locator(CAPTCHA_SELECTOR)
    return any(
        captcha_elements.nth(index).is_visible()
        for index in range(captcha_elements.count())
    )


def _prompt_manual_captcha() -> None:
    print(
        "Complete the CAPTCHA in the visible browser and click Sign In. "
        "If it expires, refresh it and try again before the login timeout."
    )


def login(page, timeout_seconds: int = 120) -> None:
    username = (os.getenv("SOPTOOLS_USERNAME") or input("SOPTools username: ")).strip()
    password = os.getenv("SOPTOOLS_PASSWORD") or getpass.getpass(
        "SOPTools password: "
    )
    if not username or not password:
        raise ValueError("SOPTools username and password are required.")

    page.goto(BASE_URL)
    page.fill('input[name="username"]', username)
    page.fill('input[name="password"]', password)
    captcha_present = _captcha_is_visible(page)
    if captcha_present:
        _prompt_manual_captcha()
    else:
        page.get_by_role("button", name="Sign In").click()
        # Some login pages only display a CAPTCHA after the first submit.
        if _captcha_is_visible(page):
            _prompt_manual_captcha()

    try:
        expect(page).to_have_url(
            LOGIN_SUCCESS_URL,
            timeout=timeout_seconds * 1000,
        )
    except (PlaywrightTimeoutError, AssertionError):
        raise TimeoutError(
            f"SOPTools login did not complete within {timeout_seconds} seconds."
        ) from None

    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(4000)
    print("Logged in successfully.")
