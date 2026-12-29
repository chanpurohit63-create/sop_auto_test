import re

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, expect

from settings import IMAGES_DIR, STRATEGY_TAB


DASHBOARD_URL = re.compile(r".*/#/user/dashboard/?(?:\?.*)?$")
STRATEGY_TABS = (
    "Scalping Bot",
    "Option Strategy Bot",
    "Pattern Bot",
    "ChartingPlatform Bot",
    "Golden Strategy Bot",
)

SCRIPT_FORM_ROUTES = {
    "Scalping Bot": (
        re.compile(r".*/#/user/newscript/scalping/?(?:\?.*)?$"),
        re.compile(r"Add Script\s*-\s*Scalping", re.I),
    ),
    "Option Strategy Bot": (
        re.compile(r".*/#/user/newscript/option/?(?:\?.*)?$"),
        re.compile(r"Add Script\s*-\s*Option Strategy", re.I),
    ),
    "Pattern Bot": (
        re.compile(r".*/#/user/newscript/pattern/?(?:\?.*)?$"),
        re.compile(r"Add Script\s*-\s*Pattern Script", re.I),
    ),
    "Golden Strategy Bot": (
        re.compile(r".*/#/user/newscript/goldenstrategy/?(?:\?.*)?$"),
        re.compile(r"Add Script\s*-\s*Golden Strategy", re.I),
    ),
}


def _unique_visible(locator, description: str):
    expect(locator).to_have_count(1, timeout=10000)
    expect(locator).to_be_visible(timeout=10000)
    return locator


def _log_navigation_failure(page, action: str, error: Exception) -> None:
    print(f"{action} failed: {error}")
    print(f"Current URL: {page.url}")
    try:
        IMAGES_DIR.mkdir(parents=True, exist_ok=True)
        screenshot_path = IMAGES_DIR / "navigation_failure.png"
        page.screenshot(path=str(screenshot_path), full_page=True)
        print(f"Navigation failure screenshot: {screenshot_path}")
    except Exception as screenshot_error:
        print(f"Could not capture navigation failure screenshot: {screenshot_error}")


def _click_dashboard_menu(page) -> None:
    if DASHBOARD_URL.fullmatch(str(page.url)):
        return

    # Scope to <nav> because Add/Update Script forms also render a Cancel
    # link pointing to "#/user/dashboard".
    dashboard_link = page.locator('nav a[href="#/user/dashboard"]')
    expect(dashboard_link).to_have_count(1, timeout=10000)

    if not dashboard_link.is_visible():
        menu_button = _unique_visible(
            page.get_by_role("button", name="Menu", exact=True),
            "Menu button",
        )
        menu_button.click()

    expect(dashboard_link).to_be_visible(timeout=10000)
    dashboard_link.click()
    expect(page).to_have_url(DASHBOARD_URL, timeout=15000)


def _select_current_script_tab(page) -> None:
    current_script_tab = _unique_visible(
        page.get_by_role("tab", name=re.compile(r"Current Script", re.I)),
        "Current Script tab",
    )
    if current_script_tab.get_attribute("aria-selected") != "true":
        current_script_tab.click()
        expect(current_script_tab).to_have_attribute(
            "aria-selected", "true", timeout=10000
        )


def _select_strategy_tab(page, strategy_name: str) -> None:
    if strategy_name not in STRATEGY_TABS:
        raise ValueError(
            f"Unsupported strategy tab {strategy_name!r}; "
            f"expected one of {list(STRATEGY_TABS)!r}."
        )

    strategy_tab = _unique_visible(
        page.get_by_role("tab", name=strategy_name, exact=True),
        f"{strategy_name!r} strategy tab",
    )
    if strategy_tab.get_attribute("aria-selected") != "true":
        strategy_tab.click()
        expect(strategy_tab).to_have_attribute(
            "aria-selected", "true", timeout=10000
        )
    _unique_visible(
        page.get_by_role("tabpanel"),
        f"{strategy_name!r} strategy panel",
    )


def _click_add_script_button(page, button) -> None:
    try:
        button.click(timeout=3000)
    except PlaywrightTimeoutError as click_error:
        button.evaluate(
            "(element) => element.scrollIntoView({block: 'center', inline: 'nearest'})"
        )
        expect(button).to_be_visible(timeout=5000)
        expect(button).to_be_enabled(timeout=5000)
        hit_target = button.evaluate(
            """element => {
                const rect = element.getBoundingClientRect();
                const target = document.elementFromPoint(
                    rect.left + rect.width / 2,
                    rect.top + rect.height / 2
                );
                return Boolean(target && (target === element || element.contains(target)));
            }"""
        )
        if not hit_target:
            raise AssertionError(
                "Add Script remains obstructed after scrolling into view."
            ) from click_error
        print(
            "Retrying Add Script after a Playwright actionability timeout; "
            "the button is visible, enabled, and receives pointer hits."
        )
        button.click(force=True, timeout=5000)


def navigate_to_current_scripts(page, strategy_name: str = STRATEGY_TAB) -> None:
    try:
        _click_dashboard_menu(page)
        _select_current_script_tab(page)
        _select_strategy_tab(page, strategy_name)
    except Exception as error:
        _log_navigation_failure(page, "Current Script navigation", error)
        raise


def open_add_script_form(page, strategy_name: str = STRATEGY_TAB) -> None:
    try:
        navigate_to_current_scripts(page, strategy_name)

        add_script_button = page.get_by_role(
            "button", name="Add Script", exact=True
        )
        if strategy_name == "ChartingPlatform Bot" and add_script_button.count() == 0:
            raise AssertionError(
                "The current ChartingPlatform Bot page does not expose an "
                "Add Script button."
            )
        expect(add_script_button).to_have_count(1, timeout=10000)
        expect(add_script_button).to_be_visible(timeout=10000)
        expect(add_script_button).to_be_enabled(timeout=10000)

        route = SCRIPT_FORM_ROUTES.get(strategy_name)
        if route is None:
            raise AssertionError(
                f"The current {strategy_name!r} page does not have a verified "
                "script creation form route."
            )

        _click_add_script_button(page, add_script_button)
        form_url, heading_name = route
        expect(page).to_have_url(form_url, timeout=15000)
        heading = _unique_visible(
            page.get_by_role("heading", name=heading_name),
            f"{strategy_name!r} Add Script form heading",
        )
        print(
            f"Loaded {strategy_name} creation form at {page.url}: "
            f"{heading.inner_text().strip()}"
        )
    except Exception as error:
        _log_navigation_failure(page, f"Opening {strategy_name!r} form", error)
        raise
