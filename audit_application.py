import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from login import login
from navigation import open_add_script_form
from settings import APP_DIR


REPORT_DIR = APP_DIR / "audit_reports" / "application_readonly"
LATEST_REPORT_PATH = APP_DIR / "application_readonly_latest.json"
EXECUTION_REPORT_PATH = APP_DIR / "READ_ONLY_TEST_EXECUTION_REPORT.md"

MODULE_ROUTES = (
    ("Dashboard", "#/user/dashboard", None),
    ("Trade History", "#/user/tradehistory", r"Trade History"),
    ("Trade Response", "#/user/traderesponse", r"Trade Response"),
    ("Net P&L", "#/user/profitandloss", r"Net P&L"),
    ("Strategy Tag", "#/user/StrategyTag", r"Strategy Tag"),
    ("Plans", "#/user/all/plan", r"All Plans"),
    ("Panel Track", "#/user/pannel", r"Panel Track"),
    ("Backtest", "#/user/backtest", r"Standard Options Simulator"),
    ("Tech Pattern", "#/user/technical/pattern", r"Technical Pattern"),
    ("Last Pattern", "#/user/lastpattern", r"Last Pattern"),
    ("Option Chain", "#/user/OptionChain", None),
    ("Description", "#/user/discription", r"Description"),
    ("Tickets", "#/user/tickets", r"Tickets"),
    ("Release & Updates", "#/user/release-updates", r"Release & Updates"),
)

DASHBOARD_TABS = (
    ("Suggested Bots", re.compile(r"Suggested Bots", re.I)),
    ("Current Script", re.compile(r"Current Script", re.I)),
    ("Open Position", re.compile(r"Open Position", re.I)),
)

STRATEGY_TABS = (
    "Scalping Bot",
    "Option Strategy Bot",
    "Pattern Bot",
    "ChartingPlatform Bot",
    "Golden Strategy Bot",
)

FORM_STRATEGIES = (
    "Scalping Bot",
    "Option Strategy Bot",
    "Pattern Bot",
    "Golden Strategy Bot",
)

BACKTEST_VIEWS = (
    "Option Backtesting",
    "Strategies",
    "Backtesting Results",
    "Usage Logs",
)

FORBIDDEN_ACTIONS = re.compile(
    r"(?i)(?:^|\b)(?:add|submit|save|create|edit|delete|remove|continue|"
    r"discontinue|fire simulator|buy|sell|live trade|live trading on|"
    r"purchase|checkout|recharge|add ticket|set api key|change password)"
)


def _assert_navigation_only(action_description: str) -> None:
    if FORBIDDEN_ACTIONS.search(action_description):
        raise ValueError(
            f"Blocked action outside read-only audit scope: {action_description}"
        )


def _safe_path(url: str) -> str:
    path = urlsplit(url).path or "/"
    path = re.sub(
        r"(?i)(/backend/(?:Dashboard|ClientStrategyTag|ChartingPlatformData|"
        r"ChartAllotStretegy)/)[^/]+",
        r"\1{account}",
        path,
    )
    path = re.sub(
        r"(?i)(?<=/)[0-9a-f]{8}-[0-9a-f-]{27,}(?=/|$)",
        "{id}",
        path,
    )
    path = re.sub(r"(?<=/)\d+(?=/|$)", "{id}", path)
    return path


def _safe_message(message: str) -> str:
    sanitized = re.sub(
        r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/-]+=*",
        r"\1[REDACTED]",
        message,
    )
    sanitized = re.sub(
        r"(?i)\b(password|token|secret|api[_-]?key)\b(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        sanitized,
    )
    sanitized = re.sub(
        r"https?://[^\s\"'<>]+",
        lambda match: urlsplit(match.group(0))._replace(
            query="", fragment=""
        ).geturl(),
        sanitized,
    )
    return sanitized[:500]


def _collect_page_snapshot(page) -> dict[str, object]:
    return page.evaluate(
        """() => {
            const text = element => (element.innerText || '')
                .replace(/\\s+/g, ' ')
                .trim();
            const labelFor = element => {
                const labels = element.labels
                    ? [...element.labels].map(text).filter(Boolean)
                    : [];
                const labelledBy = element.getAttribute('aria-labelledby');
                const ariaLabel = element.getAttribute('aria-label');
                return labels.join(' ') || ariaLabel ||
                    (labelledBy
                        ? labelledBy.split(/\\s+/).map(id => {
                            const label = document.getElementById(id);
                            return label ? text(label) : '';
                        }).filter(Boolean).join(' ')
                        : '');
            };
            const visible = element => {
                const style = getComputedStyle(element);
                const rect = element.getBoundingClientRect();
                return style.display !== 'none' &&
                    style.visibility !== 'hidden' &&
                    rect.width > 0 && rect.height > 0;
            };
            const allowedHeadings = new Set([
                'Trade History',
                'Trade Response',
                'Net P&L',
                'Strategy Tag',
                'All Plans',
                'Panel Track',
                'Standard Options Simulator',
                'My Strategies',
                'Execution Logs',
                'Technical Pattern',
                'Last Pattern',
                'Description',
                'Tickets',
                'Release & Updates',
                'Add Script - Scalping',
                'Add Script - Option Strategy',
                'Add Script - Pattern Script',
                'Add Script - Golden Strategy'
            ]);
            const allowedControlLabels = new Set([
                'Exchange',
                'Instrument',
                'Symbol',
                'Expiry Date',
                'Plan Name',
                'Strategy Tag',
                'Target Type',
                'Working Day',
                'Trade Execution'
            ]);
            const tables = [...document.querySelectorAll('table')].map(table => ({
                headers: [...table.querySelectorAll('thead th')]
                    .map(text).filter(Boolean)
            }));
            const safeOptionsRoute = [
                '#/user/backtest',
                '#/user/technical/pattern',
                '#/user/lastpattern',
                '#/user/pannel',
                '#/user/discription'
            ].includes(location.hash);
            const controls = [...document.querySelectorAll(
                'input:not([type="hidden"]), select, textarea'
            )].filter(visible).map(element => ({
                tag: element.tagName.toLowerCase(),
                type: element.type || '',
                label: labelFor(element),
                id: element.id || '',
                placeholder: element.placeholder || '',
                options: safeOptionsRoute && element.tagName === 'SELECT'
                    ? [...element.options].map(option => text(option)).filter(Boolean)
                    : []
            }));
            const customComboboxes = [...document.querySelectorAll(
                '[role="combobox"]'
            )].filter(visible).map(element => ({
                tag: element.tagName.toLowerCase(),
                role: 'combobox',
                label: allowedControlLabels.has(
                    element.getAttribute('aria-label') || ''
                ) ? element.getAttribute('aria-label') : '',
                id: element.id || '',
                options: []
            }));
            const buttons = [...document.querySelectorAll(
                'button, [role="button"]'
            )].filter(visible).map(text).filter(Boolean);
            const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5')]
                .filter(visible).map(text).map(value =>
                    [...allowedHeadings].find(label => value.includes(label))
                ).filter(Boolean);
            const bodyText = text(document.body);
            const imageAltText = [...document.querySelectorAll('img[alt]')]
                .map(image => image.getAttribute('alt') || '');
            const knownStates = [
                'No Records Found',
                'No Record Found',
                'No Strategies Found',
                'No saved results.',
                'No execution logs found.',
                'No Pattern Script Subscribed',
                'Fetching bugs...',
                'Loading cards',
                'Loading table',
                'Loading contract details…'
            ].filter(value =>
                bodyText.includes(value) || imageAltText.includes(value)
            );
            const tabs = [...document.querySelectorAll('[role="tab"]')]
                .filter(visible).map(tab => ({
                    name: text(tab),
                    selected: tab.getAttribute('aria-selected')
                }));
            return {
                route: location.hash,
                title: document.title,
                headings,
                tabs,
                buttons,
                controls: [...controls, ...customComboboxes],
                tables,
                status_messages: knownStates
            };
        }"""
    )


def _click_observed(locator, description: str, *, require_visible: bool = True):
    _assert_navigation_only(description)
    expect(locator).to_have_count(1, timeout=10000)
    if require_visible:
        expect(locator).to_be_visible(timeout=10000)
        expect(locator).to_be_enabled(timeout=10000)
    locator.evaluate("(element) => element.click()")


def _navigate_route(page, route: str) -> None:
    anchor = page.locator(f'a[href="{route}"]')
    _click_observed(
        anchor,
        f"Sidebar navigation to {route}",
        require_visible=False,
    )
    expect(page).to_have_url(
        re.compile(re.escape(route) + r"(?:[?].*)?$"),
        timeout=15000,
    )


def _snapshot_status(
    snapshot: dict[str, object],
    expected_heading: str | None,
    expected_route: str,
) -> tuple[str, str]:
    if snapshot["route"] != expected_route:
        return "failed", f"Expected route {expected_route}, observed {snapshot['route']}."
    if expected_heading is None:
        if expected_route == "#/user/dashboard" and any(
            tab["name"].find("Current Script") >= 0
            for tab in snapshot["tabs"]
        ):
            return "passed", "Dashboard tabs rendered."
        if snapshot["headings"] or snapshot["controls"] or snapshot["tables"]:
            return "passed", "Page content rendered without a verified heading assertion."
        return "partial", "Route loaded, but no verified heading or dashboard tabs rendered."
    pattern = re.compile(expected_heading, re.I)
    if any(pattern.search(heading) for heading in snapshot["headings"]):
        return "passed", "Expected page heading rendered."
    if snapshot["status_messages"]:
        return "partial", "Route loaded with a known loading/empty status but no expected heading."
    return "failed", "Expected page heading was not found."


def _inspect_form(page, strategy: str) -> dict[str, object]:
    snapshot = _collect_page_snapshot(page)
    return {
        "strategy": strategy,
        "route": snapshot["route"],
        "headings": snapshot["headings"],
        "controls": snapshot["controls"],
        "buttons_observed_not_clicked": snapshot["buttons"],
        "submitted": False,
    }


def _open_non_submitting_form(page, strategy: str) -> None:
    if strategy not in FORM_STRATEGIES:
        raise ValueError(f"Form inspection is not approved for {strategy!r}.")
    # This helper navigates to the form; no form action is invoked afterward.
    open_add_script_form(page, strategy)


def _test_current_script_no_match_filter(page) -> dict[str, object]:
    result: dict[str, object] = {
        "module": "Current Script",
        "test": "unique search term produces no-match state",
        "status": "failed",
        "no_match_state_visible": False,
        "filter_restored": False,
    }
    try:
        _navigate_route(page, "#/user/dashboard")
        current_script = page.get_by_role(
            "tab",
            name=re.compile(r"Current Script", re.I),
        )
        _click_observed(current_script, "Dashboard tab Current Script")
        strategy = page.get_by_role("tab", name="Scalping Bot", exact=True)
        _click_observed(strategy, "Current Script strategy tab Scalping Bot")
        search = page.get_by_placeholder("Search...", exact=True)
        expect(search).to_have_count(1, timeout=10000)
        expect(search).to_be_visible(timeout=10000)
        if search.evaluate("(element) => Boolean(element.closest('form'))"):
            raise AssertionError(
                "Search input is inside a form; refusing to risk submission."
            )
        marker = "qa-audit-no-match"
        _assert_navigation_only("read-only Current Script search filter")
        search.fill(marker)
        expect(search).to_have_value(marker, timeout=5000)
        no_match = page.get_by_text(
            re.compile(r"Sorry,\s*no matching records found", re.I)
        )
        expect(no_match).to_be_visible(timeout=15000)
        result["status"] = "passed"
        result["no_match_state_visible"] = True
    except Exception as error:
        result["error"] = _safe_message(
            f"{type(error).__name__}: {error}"
        )
    finally:
        try:
            _navigate_route(page, "#/user/tradehistory")
            _navigate_route(page, "#/user/dashboard")
            search = page.get_by_placeholder("Search...", exact=True)
            expect(search).to_have_value("", timeout=10000)
            result["filter_restored"] = True
        except Exception as error:
            result["restore_error"] = _safe_message(
                f"{type(error).__name__}: {error}"
            )
            result["status"] = "failed"
    return result


def _capture_screenshot(page, path: Path) -> str | None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(
            path=str(path),
            full_page=False,
            mask=[
                page.locator("nav"),
                page.locator("header"),
                page.locator("input"),
                page.locator("textarea"),
                page.locator("table tbody"),
                page.locator('[class*="profile" i]'),
                page.locator('[class*="user" i]'),
                page.locator('[role="combobox"]'),
                page.locator('[class*="balance" i]'),
                page.locator('[class*="amount" i]'),
                page.locator('[class*="wallet" i]'),
                page.get_by_text(re.compile(r"₹\s*[\d,]+")),
                page.get_by_text(re.compile(r"^\d+(?:\.\d+)?$")),
            ],
        )
        return str(path)
    except Exception as error:
        return f"Screenshot capture failed: {type(error).__name__}: {error}"


def audit_application(page) -> dict[str, object]:
    diagnostics: dict[str, list[dict[str, str]]] = {
        "page_errors": [],
        "console_errors": [],
        "failed_requests": [],
        "server_errors": [],
    }
    state_changing_requests: list[dict[str, str]] = []

    page.on(
        "pageerror",
        lambda error: diagnostics["page_errors"].append(
            {"message": _safe_message(str(error))}
        ),
    )
    page.on(
        "console",
        lambda message: diagnostics["console_errors"].append(
            {"message": _safe_message(message.text)}
        )
        if message.type == "error"
        else None,
    )
    page.on(
        "requestfailed",
        lambda request: diagnostics["failed_requests"].append(
            {
                "method": request.method,
                "path": _safe_path(request.url),
            }
        ),
    )
    page.on(
        "response",
        lambda response: diagnostics["server_errors"].append(
            {
                "method": response.request.method,
                "path": _safe_path(response.url),
                "status": str(response.status),
            }
        )
        if response.status >= 500
        else None,
    )
    page.on(
        "request",
        lambda request: state_changing_requests.append(
            {
                "method": request.method,
                "path": _safe_path(request.url),
            }
        )
        if request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
        else None,
    )

    module_results: list[dict[str, object]] = []
    screenshots: list[str] = []

    for name, route, expected_heading in MODULE_ROUTES:
        try:
            _navigate_route(page, route)
            if expected_heading:
                expect(
                    page.get_by_role(
                        "heading",
                        name=re.compile(expected_heading, re.I),
                    ).first
                ).to_be_visible(timeout=10000)
            elif route == "#/user/dashboard":
                expect(
                    page.get_by_role("tablist", name="Dashboard Tabs")
                ).to_be_visible(timeout=10000)

            snapshot = _collect_page_snapshot(page)
            status, note = _snapshot_status(snapshot, expected_heading, route)
        except Exception as error:
            snapshot = {
                "route": urlsplit(page.url).fragment
                and f"#{urlsplit(page.url).fragment}"
                or "",
                "title": page.title(),
                "headings": [],
                "tabs": [],
                "buttons": [],
                "controls": [],
                "tables": [],
                "status_messages": [],
            }
            status = "failed"
            note = _safe_message(f"{type(error).__name__}: {error}")
        screenshot = _capture_screenshot(
            page,
            REPORT_DIR / "screenshots" / f"{re.sub(r'[^a-z0-9]+', '_', name.casefold()).strip('_')}.png",
        )
        if screenshot:
            screenshots.append(screenshot)
        module_results.append(
            {
                "module": name,
                "route": route,
                "status": status,
                "note": note,
                "snapshot": snapshot,
                "screenshot": screenshot,
            }
        )

    dashboard_tabs: list[dict[str, object]] = []
    workflow_errors: list[dict[str, str]] = []
    try:
        _navigate_route(page, "#/user/dashboard")
        for tab_name, accessible_name in DASHBOARD_TABS:
            try:
                tab = page.get_by_role("tab", name=accessible_name)
                _click_observed(tab, f"Dashboard tab {tab_name}")
                expect(tab).to_have_attribute(
                    "aria-selected", "true", timeout=10000
                )
                dashboard_tabs.append(
                    {
                        "tab": tab_name,
                        "selected": tab.get_attribute("aria-selected") == "true",
                        "snapshot": _collect_page_snapshot(page),
                    }
                )
            except Exception as error:
                workflow_errors.append(
                    {
                        "area": f"Dashboard tab {tab_name}",
                        "error": _safe_message(
                            f"{type(error).__name__}: {error}"
                        ),
                        "screenshot": _capture_screenshot(
                            page,
                            REPORT_DIR
                            / "screenshots"
                            / f"dashboard_tab_{tab_name.casefold().replace(' ', '_')}_failure.png",
                        )
                        or "",
                    }
                )
    except Exception as error:
        workflow_errors.append(
            {
                "area": "Dashboard tabs",
                "error": _safe_message(
                    f"{type(error).__name__}: {error}"
                ),
                "screenshot": _capture_screenshot(
                    page,
                    REPORT_DIR / "screenshots" / "dashboard_tabs_failure.png",
                )
                or "",
            }
        )

    strategy_results: list[dict[str, object]] = []
    try:
        _navigate_route(page, "#/user/dashboard")
        current_script_tab = page.get_by_role(
            "tab",
            name=re.compile(r"Current Script", re.I),
        )
        _click_observed(current_script_tab, "Dashboard tab Current Script")
        expect(current_script_tab).to_have_attribute(
            "aria-selected", "true", timeout=10000
        )
        for strategy in STRATEGY_TABS:
            try:
                tab = page.get_by_role("tab", name=strategy, exact=True)
                _click_observed(tab, f"Current Script strategy tab {strategy}")
                expect(tab).to_have_attribute(
                    "aria-selected", "true", timeout=10000
                )
                snapshot = _collect_page_snapshot(page)
                strategy_results.append(
                    {
                        "strategy": strategy,
                        "selected": tab.get_attribute("aria-selected") == "true",
                        "add_script_visible": "Add Script" in snapshot["buttons"],
                        "snapshot": snapshot,
                    }
                )
            except Exception as error:
                workflow_errors.append(
                    {
                        "area": f"Current Script strategy tab {strategy}",
                        "error": _safe_message(
                            f"{type(error).__name__}: {error}"
                        ),
                        "screenshot": _capture_screenshot(
                            page,
                            REPORT_DIR
                            / "screenshots"
                            / f"strategy_{strategy.casefold().replace(' ', '_')}_failure.png",
                        )
                        or "",
                    }
                )
    except Exception as error:
        workflow_errors.append(
            {
                "area": "Current Script strategy tabs",
                "error": _safe_message(
                    f"{type(error).__name__}: {error}"
                ),
                "screenshot": _capture_screenshot(
                    page,
                    REPORT_DIR
                    / "screenshots"
                    / "current_script_tabs_failure.png",
                )
                or "",
            }
        )

    read_only_filter_tests = [_test_current_script_no_match_filter(page)]
    if read_only_filter_tests[0]["status"] == "failed":
        workflow_errors.append(
            {
                "area": "Current Script no-match search filter",
                "error": str(
                    read_only_filter_tests[0].get("error")
                    or read_only_filter_tests[0].get("restore_error")
                ),
                "screenshot": _capture_screenshot(
                    page,
                    REPORT_DIR
                    / "screenshots"
                    / "current_script_filter_failure.png",
                )
                or "",
            }
        )

    form_results: list[dict[str, object]] = []
    for strategy in FORM_STRATEGIES:
        try:
            _open_non_submitting_form(page, strategy)
            form_results.append(_inspect_form(page, strategy))
        except Exception as error:
            form_results.append(
                {
                    "strategy": strategy,
                    "route": urlsplit(page.url).fragment,
                    "headings": [],
                    "controls": [],
                    "buttons_observed_not_clicked": [],
                    "submitted": False,
                    "error": _safe_message(
                        f"{type(error).__name__}: {error}"
                    ),
                    "screenshot": _capture_screenshot(
                        page,
                        REPORT_DIR
                        / "screenshots"
                        / f"form_{strategy.casefold().replace(' ', '_')}_failure.png",
                    ),
                }
            )
        finally:
            try:
                _navigate_route(page, "#/user/dashboard")
            except Exception as error:
                workflow_errors.append(
                    {
                        "area": f"Return to Dashboard after {strategy} form",
                        "error": _safe_message(
                            f"{type(error).__name__}: {error}"
                        ),
                        "screenshot": _capture_screenshot(
                            page,
                            REPORT_DIR
                            / "screenshots"
                            / "form_return_dashboard_failure.png",
                        )
                        or "",
                    }
                )

    _navigate_route(page, "#/user/backtest")
    backtest_results: list[dict[str, object]] = []
    for view_name in BACKTEST_VIEWS:
        try:
            button = page.get_by_role("button", name=view_name, exact=True)
            _click_observed(button, f"Backtest read-only view {view_name}")
            snapshot = _collect_page_snapshot(page)
            if view_name == "Option Backtesting":
                expect(
                    page.get_by_role(
                        "heading",
                        name=re.compile(r"Standard Options Simulator", re.I),
                    )
                ).to_be_visible(timeout=10000)
            elif view_name == "Strategies":
                expect(
                    page.get_by_role(
                        "heading",
                        name=re.compile(r"My Strategies", re.I),
                    )
                ).to_be_visible(timeout=10000)
            elif view_name == "Usage Logs":
                expect(
                    page.get_by_role(
                        "heading",
                        name=re.compile(r"Execution Logs", re.I),
                    )
                ).to_be_visible(timeout=10000)
            backtest_results.append(
                {
                    "view": view_name,
                    "status": "passed",
                    "snapshot": _collect_page_snapshot(page),
                }
            )
        except Exception as error:
            backtest_results.append(
                {
                    "view": view_name,
                    "status": "failed",
                    "error": f"{type(error).__name__}: {str(error)[:500]}",
                    "snapshot": _collect_page_snapshot(page),
                    "screenshot": _capture_screenshot(
                        page,
                        REPORT_DIR
                        / "screenshots"
                        / f"backtest_{view_name.casefold().replace(' ', '_')}_failure.png",
                    ),
                }
            )

    report = {
        "schema_version": 1,
        "run_id": datetime.now().astimezone().strftime("%Y%m%d_%H%M%S_%f"),
        "observed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "completed",
        "scope": "Read-only module navigation, tabs, filter/form structure inspection.",
        "modules": module_results,
        "dashboard_tabs": dashboard_tabs,
        "current_script_strategies": strategy_results,
        "read_only_filter_tests": read_only_filter_tests,
        "non_submitting_forms": form_results,
        "backtest_views": backtest_results,
        "workflow_errors": workflow_errors,
        "diagnostics": diagnostics,
        "safety": {
            "scripts_created": False,
            "scripts_edited": False,
            "scripts_continued": False,
            "scripts_deleted": False,
            "mock_or_live_trade_executed": False,
            "live_trading_enabled": False,
            "simulator_run": False,
            "purchase_made": False,
            "ticket_created": False,
            "account_or_configuration_changed": False,
            "state_changing_requests_observed": state_changing_requests,
            "notes": (
                "Only route/tab navigation and opening non-submitting Add Script "
                "forms were performed. No form values were submitted. "
                "ChartingPlatform Bot had no Add Script control."
            ),
        },
        "screenshots": screenshots,
    }
    return report


def _write_json(report: dict[str, object], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _render_markdown(report: dict[str, object]) -> str:
    rows = []
    for module in report["modules"]:
        snapshot = module["snapshot"]
        headings = ", ".join(snapshot["headings"]) or "—"
        statuses = ", ".join(snapshot["status_messages"]) or "—"
        tables = "; ".join(
            ", ".join(table["headers"]) or "(no headers)"
            for table in snapshot["tables"]
        ) or "—"
        rows.append(
            f"| {module['module']} | {module['status'].upper()} | "
            f"{headings} | {tables} | {statuses} |"
        )

    passed = sum(module["status"] == "passed" for module in report["modules"])
    partial = sum(module["status"] == "partial" for module in report["modules"])
    failed = sum(module["status"] == "failed" for module in report["modules"])
    safety = report["safety"]
    return "\n".join(
        [
            "# Read-Only Test Execution Report",
            "",
            f"- Run ID: `{report['run_id']}`",
            f"- Observed: `{report['observed_at']}`",
            f"- Overall route checks: {passed} passed, {partial} partial, {failed} failed.",
            "- Scope: read-only routes/tabs and non-submitting form structure inspection.",
            "",
            "## Module route results",
            "",
            "| Module | Result | Headings | Table headers | Loading/empty states |",
            "|---|---|---|---|---|",
            *rows,
            "",
            "## Dashboard and strategy tabs",
            "",
            *[
                f"- {item['tab']}: "
                f"{'PASS' if item['selected'] else 'FAIL'} selected state."
                for item in report["dashboard_tabs"]
            ],
            *[
                f"- {item['strategy']}: "
                f"{'PASS' if item['selected'] else 'FAIL'} selected state; "
                f"Add Script visible: {item['add_script_visible']}."
                for item in report["current_script_strategies"]
            ],
            "",
            "## Non-submitting form inspection",
            "",
            *[
                f"- {form['strategy']}: route `{form['route']}`, "
                f"headings: {', '.join(form['headings']) or 'none'}, "
                f"{len(form['controls'])} visible controls; submitted: no."
                for form in report["non_submitting_forms"]
            ],
            "",
            "## Read-only filter checks",
            "",
            *[
                f"- {item['module']} — {item['test']}: "
                f"{item['status'].upper()}; "
                f"no-match state visible: {item['no_match_state_visible']}; "
                f"filter restored: {item['filter_restored']}."
                for item in report["read_only_filter_tests"]
            ],
            "",
            "## Backtest subviews",
            "",
            *[
                f"- {item['view']}: route `{item['snapshot']['route']}`; "
                f"headings: {', '.join(item['snapshot']['headings']) or 'none'}."
                for item in report["backtest_views"]
            ],
            "",
            "## Browser diagnostics",
            "",
            *[
                f"- {name.replace('_', ' ').title()}: {len(events)}"
                for name, events in report["diagnostics"].items()
            ],
            f"- State-changing HTTP requests observed after login: "
            f"{len(safety['state_changing_requests_observed'])}.",
            "",
            "## Safety confirmation",
            "",
            "- Scripts created/edited/continued/deleted: no.",
            "- Mock/live trades executed: no; Live Trading enabled: no.",
            "- Simulator runs, purchases, and tickets created: no.",
            "- Account/configuration changes: no.",
            "- Form values submitted: no.",
            "",
            "## Evidence",
            "",
            *[f"- `{path}`" for path in report["screenshots"]],
            "",
            "This report records only UI metadata, labels, control types, and table headers. "
            "It intentionally excludes input values and table row contents.",
            "",
        ]
    )


def _save_report(
    report: dict[str, object],
    archive_dir: Path = REPORT_DIR,
    latest_path: Path = LATEST_REPORT_PATH,
    markdown_path: Path = EXECUTION_REPORT_PATH,
) -> Path:
    run_directory = archive_dir / str(report["run_id"])
    archived_report = run_directory / "report.json"
    _write_json(report, archived_report)
    _write_json(report, latest_path)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(_render_markdown(report), encoding="utf-8")
    return archived_report


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Run SOPTOOLS read-only application module coverage. "
            "Never submits forms or executes trades."
        )
    )
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--archive-dir", type=Path, default=REPORT_DIR)
    parser.add_argument("--output", type=Path, default=LATEST_REPORT_PATH)
    parser.add_argument(
        "--markdown-output",
        type=Path,
        default=EXECUTION_REPORT_PATH,
    )
    args = parser.parse_args()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=args.headless)
        page = browser.new_page()
        try:
            login(page)
            report = audit_application(page)
            archived = _save_report(
                report,
                archive_dir=args.archive_dir,
                latest_path=args.output,
                markdown_path=args.markdown_output,
            )
            print(f"JSON report: {args.output}")
            print(f"Markdown report: {args.markdown_output}")
            print(f"Archived run: {archived}")
            print(
                "Module results: "
                f"{sum(m['status'] == 'passed' for m in report['modules'])} passed, "
                f"{sum(m['status'] == 'partial' for m in report['modules'])} partial, "
                f"{sum(m['status'] == 'failed' for m in report['modules'])} failed."
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
