import argparse
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from playwright.sync_api import expect, sync_playwright

from login import login
from navigation import open_add_script_form, navigate_to_current_scripts
from settings import APP_DIR, STRATEGY_TAB


INVENTORY_PATH = APP_DIR / "current_script_scalping_inventory.json"
LATEST_REPORT_PATH = APP_DIR / "current_script_scalping_latest.json"
REPORT_ARCHIVE_DIR = APP_DIR / "audit_reports" / "current_script"
DASHBOARD_ROUTE = re.compile(r".*/#/user/dashboard/?(?:\?.*)?$")
SCALPING_FORM_ROUTE = re.compile(r".*/#/user/newscript/scalping/?(?:\?.*)?$")
EXPECTED_TABLE_HEADERS = [
    "S.No",
    "Trading",
    "Symbol",
    "LivePrice",
    "Expiry Type",
    "Scalp Type",
    "Target Type",
    "Unique Name",
    "Trade Execution",
    "Action",
]
IMPORTANT_SCALPING_FIELDS = [
    "firsttradelowerprice",
    "firsttradehigherprice",
    "reentryvalue",
    "bookingvalue",
    "lowerrange",
    "higherrange",
    "repeatationcount",
    "profit",
    "loss",
    "lot",
    "tradecount",
    "stepup",
    "incrementvalue",
    "group",
]


def _safe_diagnostic_message(message: str) -> str:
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

    def safe_url(match: re.Match[str]) -> str:
        parts = urlsplit(match.group(0))
        return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))

    return re.sub(r"https?://[^\s\"'<>]+", safe_url, sanitized)[:500]


def _read_dropdown_options(page, control) -> list[str]:
    expect(control).to_be_visible(timeout=10000)
    control.click()
    listbox = page.get_by_role("listbox")
    expect(listbox).to_have_count(1, timeout=10000)
    options = [
        text.strip()
        for text in listbox.get_by_role("option").all_text_contents()
        if text.strip()
    ]
    page.keyboard.press("Escape")
    return options


def _dashboard_inventory(page) -> dict[str, object]:
    expect(page).to_have_url(DASHBOARD_ROUTE, timeout=15000)

    tabs = page.get_by_role("tab")
    strategy_tabs = [
        "Scalping Bot",
        "Option Strategy Bot",
        "Pattern Bot",
        "ChartingPlatform Bot",
        "Golden Strategy Bot",
    ]
    for strategy in strategy_tabs:
        tab = page.get_by_role("tab", name=strategy, exact=True)
        expect(tab).to_have_count(1, timeout=10000)
        expect(tab).to_be_visible(timeout=10000)

    selected_strategy = page.get_by_role("tab", name=STRATEGY_TAB, exact=True)
    expect(selected_strategy).to_have_attribute("aria-selected", "true")
    expect(tabs).to_have_count(8, timeout=10000)

    search = page.get_by_placeholder("Search...", exact=True)
    expect(search).to_have_count(1, timeout=10000)
    expect(search).to_be_visible(timeout=10000)

    add_script = page.get_by_role("button", name="Add Script", exact=True)
    expect(add_script).to_have_count(1, timeout=10000)
    expect(add_script).to_be_visible(timeout=10000)

    data_table = None
    table_headers: list[str] = []
    for table in page.locator("table").all():
        candidate_headers = [
            text.strip()
            for text in table.locator("thead th").all_text_contents()
        ]
        if "Unique Name" in candidate_headers and "Trade Execution" in candidate_headers:
            data_table = table
            table_headers = candidate_headers
            break
    if data_table is None:
        raise AssertionError(
            "Current Script table with Unique Name and Trade Execution "
            "columns was not found."
        )
    if table_headers != EXPECTED_TABLE_HEADERS:
        raise AssertionError(
            f"Current Script column drift: expected {EXPECTED_TABLE_HEADERS!r}, "
            f"found {table_headers!r}."
        )

    page_size = page.get_by_role(
        "combobox",
        name=re.compile(r"Rows per page", re.I),
    )
    expect(page_size).to_have_count(1, timeout=10000)
    rows_per_page = _read_dropdown_options(page, page_size)

    status_actions = sorted(
        {
            text.strip()
            for text in data_table.locator("tbody tr button").all_text_contents()
            if text.strip().casefold() in {"continue", "discontinue"}
        }
    )

    return {
        "strategy_tabs": strategy_tabs,
        "selected_strategy": STRATEGY_TAB,
        "table_headers": table_headers,
        "search_placeholder": "Search...",
        "add_script_button": "Add Script",
        "row_status_actions": status_actions,
        "rows_per_page": rows_per_page,
    }


def _form_inventory(page) -> dict[str, object]:
    expect(page).to_have_url(SCALPING_FORM_ROUTE, timeout=15000)
    heading = page.get_by_role(
        "heading",
        name=re.compile(r"Add Script\s*-\s*Scalping", re.I),
    )
    expect(heading).to_have_count(1, timeout=10000)
    expect(heading).to_be_visible(timeout=10000)

    native_dropdowns = page.locator("select").evaluate_all(
        """elements => elements.map(element => {
            const label = [...document.querySelectorAll('label')]
                .find(candidate => candidate.htmlFor === element.id);
            return {
                id: element.id,
                label: label ? label.innerText.replace(/\\s*\\*\\s*$/, '').trim() : element.id,
                options: [...element.options].map(option => option.label.trim())
            };
        })"""
    )

    react_dropdowns = []
    controls = page.locator(".react-select__control")
    for index in range(controls.count()):
        control = controls.nth(index)
        label = control.evaluate(
            """element => {
                const container = element.closest('[class*=mb], .row, .form-group');
                return (container?.innerText || element.parentElement?.parentElement?.innerText || '')
                    .trim()
                    .split('\\n')[0]
                    .trim();
            }"""
        )
        react_dropdowns.append(
            {
                "label": label,
                "observed_options": _read_dropdown_options(page, control),
                "dynamic": True,
            }
        )

    weekday_input = page.locator("input#multiSelection")
    expect(weekday_input).to_have_count(1, timeout=10000)
    working_day_options = _read_dropdown_options(page, weekday_input)
    weekday_label = page.locator("label").filter(
        has_text=re.compile(r"Working Day")
    )
    expect(weekday_label).to_have_count(1, timeout=10000)
    expect(weekday_label).to_be_visible(timeout=10000)

    labels = [
        {
            "text": text.strip().replace("\n", " "),
            "for": label.get_attribute("for") or "",
        }
        for label in page.locator("label").all()
        if (text := label.inner_text().strip())
    ]
    inputs = page.locator("input").evaluate_all(
        """elements => elements
            .filter(element => !['hidden', 'file'].includes(element.type))
            .map(element => ({
                id: element.id,
                name: element.name,
                placeholder: element.placeholder,
                type: element.type
            }))"""
    )
    controls = page.locator(
        'input:not([type="hidden"]):not([type="file"]), select, textarea'
    ).evaluate_all(
        """elements => elements.map(element => {
            const labels = element.labels
                ? [...element.labels].map(label => label.innerText.trim()).filter(Boolean)
                : [];
            const ariaLabel = element.getAttribute('aria-label') || '';
            const ariaLabelledBy = element.getAttribute('aria-labelledby') || '';
            const container = element.closest('.form-group, .row, [class*=mb-]');
            const visibleLabel = (container?.innerText || '')
                .trim()
                .split('\\n')
                .map(text => text.trim())
                .find(Boolean) || '';
            return {
                id: element.id,
                role: element.getAttribute('role') || element.tagName.toLowerCase(),
                labels,
                aria_label: ariaLabel,
                aria_labelledby: ariaLabelledBy,
                visible_label: visibleLabel
            };
        })"""
    )
    unlabelled_controls = [
        {
            "id": control["id"],
            "role": control["role"],
            "visible_label": control["visible_label"],
        }
        for control in controls
        if not (
            control["labels"]
            or control["aria_label"]
            or control["aria_labelledby"]
        )
    ]
    time_picker_count = page.locator(
        'button[aria-label^="Choose time"]'
    ).count()

    ids = page.locator("[id]").evaluate_all(
        "elements => elements.map(element => element.id).filter(Boolean)"
    )
    id_counts = Counter(ids)
    duplicate_ids = sorted(
        element_id
        for element_id, count in id_counts.items()
        if count > 1
    )
    duplicate_id_counts = {
        element_id: id_counts[element_id]
        for element_id in duplicate_ids
    }

    form_actions = [
        text.strip()
        for text in page.get_by_role("button").all_text_contents()
        if text.strip() in {"Check PnL", "Set Template", "Cancel", "Add"}
    ]
    return {
        "heading": heading.inner_text().strip(),
        "native_dropdowns": native_dropdowns,
        "react_dropdowns": react_dropdowns,
        "working_day_options": working_day_options,
        "labels": labels,
        "inputs": inputs,
        "unlabelled_controls": unlabelled_controls,
        "important_fields": [
            field
            for field in IMPORTANT_SCALPING_FIELDS
            if any(input_field["id"] == field for input_field in inputs)
        ],
        "time_picker_count": time_picker_count,
        "duplicate_dom_ids": duplicate_ids,
        "duplicate_dom_id_counts": duplicate_id_counts,
        "form_actions_observed_not_clicked": form_actions,
    }


def _findings(
    dashboard: dict[str, object],
    form: dict[str, object],
    baseline_path: Path = INVENTORY_PATH,
) -> list[dict[str, object]]:
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    baseline_dashboard = baseline["dashboard"]
    baseline_form = baseline["scalping_form"]

    duplicate_ids = form["duplicate_dom_ids"]
    duplicate_id_counts = form["duplicate_dom_id_counts"]
    findings = []
    for duplicate_id in duplicate_ids:
        detail = (
            "The Working Day selector wrapper and its input both use "
            "id=multiSelection."
            if duplicate_id == "multiSelection"
            else f"More than one DOM element uses id={duplicate_id!r}."
        )
        findings.append(
            {
                "id": f"duplicate-dom-id-{duplicate_id}",
                "severity": "medium",
                "description": detail,
                "expected_matches": 1,
                "observed_matches": duplicate_id_counts[duplicate_id],
            }
        )

    unlabelled_controls = form.get("unlabelled_controls", [])
    if unlabelled_controls:
        findings.append(
            {
                "id": "form-controls-without-programmatic-label",
                "severity": "medium",
                "description": (
                    "One or more visible form controls have no associated "
                    "label, aria-label, or aria-labelledby attribute."
                ),
                "observed_controls": unlabelled_controls,
            }
        )

    for key in ("strategy_tabs", "table_headers", "rows_per_page"):
        expected = baseline_dashboard[key]
        actual = dashboard[key]
        if actual != expected:
            findings.append(
                {
                    "id": f"dashboard-drift-{key}",
                    "severity": "medium",
                    "description": (
                        f"Current Script dashboard {key} differ from the "
                        "stored baseline."
                    ),
                    "expected": expected,
                    "observed": actual,
                }
            )

    baseline_native = {
        dropdown["id"]: dropdown["options"]
        for dropdown in baseline_form["native_dropdowns"]
    }
    current_native = {
        dropdown["id"]: dropdown["options"]
        for dropdown in form["native_dropdowns"]
    }
    for dropdown_id, expected in baseline_native.items():
        actual = current_native.get(dropdown_id)
        if actual != expected:
            findings.append(
                {
                    "id": f"form-drift-{dropdown_id}",
                    "severity": "medium",
                    "description": (
                        f"Scalping form dropdown {dropdown_id!r} differs "
                        "from the stored baseline."
                    ),
                    "expected": expected,
                    "observed": actual,
                }
            )

    if form["important_fields"] != baseline_form["important_fields"]:
        findings.append(
            {
                "id": "form-drift-important-fields",
                "severity": "medium",
                "description": (
                    "One or more important Scalping form fields are missing "
                    "or changed."
                ),
                "expected": baseline_form["important_fields"],
                "observed": form["important_fields"],
            }
        )
    if form["time_picker_count"] != baseline_form["time_picker_count"]:
        findings.append(
            {
                "id": "form-drift-time-pickers",
                "severity": "medium",
                "description": "Scalping form time picker controls changed.",
                "expected": baseline_form["time_picker_count"],
                "observed": form["time_picker_count"],
            }
        )

    baseline_react = {
        dropdown["label"]: dropdown["observed_options"]
        for dropdown in baseline_form["react_dropdowns"]
    }
    current_react = {
        dropdown["label"]: dropdown["observed_options"]
        for dropdown in form["react_dropdowns"]
    }
    for label, expected in baseline_react.items():
        actual = current_react.get(label)
        if actual != expected:
            findings.append(
                {
                    "id": f"react-dropdown-drift-{label.casefold().replace(' ', '-')}",
                    "severity": "low",
                    "description": (
                        f"Observed options for dynamic dropdown {label!r} "
                        "changed; review whether the difference is expected."
                    ),
                    "expected": expected,
                    "observed": actual,
                }
            )

    expected_working_days = next(
        dropdown["observed_options"]
        for dropdown in baseline_form["react_dropdowns"]
        if dropdown["label"] == "Working Day"
    )
    if form["working_day_options"] != expected_working_days:
        findings.append(
            {
                "id": "react-dropdown-drift-working-day",
                "severity": "low",
                "description": "Observed Working Day options changed.",
                "expected": expected_working_days,
                "observed": form["working_day_options"],
            }
        )
    return findings


def audit(page) -> dict[str, object]:
    if STRATEGY_TAB != "Scalping Bot":
        raise ValueError(
            "The saved audit baseline covers 'Scalping Bot' only; "
            f"STRATEGY_TAB is {STRATEGY_TAB!r}."
        )

    diagnostics: dict[str, list[dict[str, str]]] = {
        "page_errors": [],
        "console_errors": [],
        "failed_requests": [],
        "server_errors": [],
    }

    def safe_path(url: str) -> str:
        return urlsplit(url).path or "/"

    page.on(
        "pageerror",
        lambda error: diagnostics["page_errors"].append(
            {"message": _safe_diagnostic_message(str(error))}
        ),
    )
    page.on(
        "console",
        lambda message: diagnostics["console_errors"].append(
            {"message": _safe_diagnostic_message(message.text)}
        )
        if message.type == "error"
        else None,
    )
    page.on(
        "requestfailed",
        lambda request: diagnostics["failed_requests"].append(
            {"method": request.method, "path": safe_path(request.url)}
        ),
    )
    page.on(
        "response",
        lambda response: diagnostics["server_errors"].append(
            {
                "method": response.request.method,
                "path": safe_path(response.url),
                "status": str(response.status),
            }
        )
        if response.status >= 500
        else None,
    )

    navigate_to_current_scripts(page, STRATEGY_TAB)
    dashboard = _dashboard_inventory(page)
    open_add_script_form(page, STRATEGY_TAB)
    form = _form_inventory(page)

    findings = _findings(dashboard, form)
    for diagnostic_name, events in diagnostics.items():
        if events:
            findings.append(
                {
                    "id": f"browser-{diagnostic_name.replace('_', '-')}",
                    "severity": "medium",
                    "description": (
                        f"Browser diagnostics recorded {len(events)} "
                        f"{diagnostic_name.replace('_', ' ')} during the audit."
                    ),
                    "evidence": events,
                }
            )

    return {
        "schema_version": 1,
        "observed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_id": datetime.now().astimezone().strftime("%Y%m%d_%H%M%S_%f"),
        "status": "completed",
        "scope": {
            "panel": "Current Script",
            "strategy": STRATEGY_TAB,
            "dashboard_route": "/#/user/dashboard",
            "form_route": "/#/user/newscript/scalping",
        },
        "dashboard": dashboard,
        "scalping_form": form,
        "findings": findings,
        "diagnostics": diagnostics,
        "safety": {
            "script_created": False,
            "script_edited": False,
            "script_continued": False,
            "script_deleted": False,
            "live_trading_enabled": False,
            "notes": (
                "The Add Script control was clicked only to open the form. "
                "No form action was clicked and no script state was changed."
            ),
        },
    }


def _write_inventory(inventory: dict[str, object], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(inventory, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _save_report(
    report: dict[str, object],
    archive_dir: Path = REPORT_ARCHIVE_DIR,
    latest_path: Path = LATEST_REPORT_PATH,
) -> Path:
    run_directory = archive_dir / str(report["run_id"])
    archived_report = run_directory / "report.json"
    _write_inventory(report, archived_report)
    _write_inventory(report, latest_path)
    return archived_report


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only Current Script / Scalping Bot UI audit. "
            "Does not create, edit, continue, or delete scripts."
        )
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=LATEST_REPORT_PATH,
        help=f"Audit output path (default: {LATEST_REPORT_PATH}).",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run Chromium headless; omit to allow interactive CAPTCHA completion.",
    )
    parser.add_argument(
        "--archive-dir",
        type=Path,
        default=REPORT_ARCHIVE_DIR,
        help=f"Directory for per-run reports (default: {REPORT_ARCHIVE_DIR}).",
    )
    args = parser.parse_args()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=args.headless)
        page = browser.new_page()
        try:
            login(page)
            inventory = audit(page)
            archived_report = _save_report(
                inventory,
                archive_dir=args.archive_dir,
                latest_path=args.output,
            )
            print(f"UI inventory saved to: {args.output}")
            print(f"Archived run: {archived_report}")
            print(f"Findings: {len(inventory['findings'])}")
            for finding in inventory["findings"]:
                print(
                    f"{finding['severity'].upper()}: "
                    f"{finding['description']}"
                )
        except Exception as error:
            print(f"Current Script audit failed: {error}")
            print(f"Current URL: {page.url}")
            failure_report = {
                "schema_version": 1,
                "run_id": datetime.now().astimezone().strftime(
                    "%Y%m%d_%H%M%S_%f"
                ),
                "observed_at": datetime.now()
                .astimezone()
                .isoformat(timespec="seconds"),
                "status": "failed",
                "scope": {
                    "panel": "Current Script",
                    "strategy": STRATEGY_TAB,
                },
                "findings": [
                    {
                        "id": "audit-run-failed",
                        "severity": "high",
                        "description": (
                            f"Audit stopped with {type(error).__name__}: "
                            f"{_safe_diagnostic_message(str(error))}"
                        ),
                        "route": urlsplit(page.url).path,
                    }
                ],
                "safety": {
                    "script_created": False,
                    "script_edited": False,
                    "script_continued": False,
                    "script_deleted": False,
                    "live_trading_enabled": False,
                },
            }
            archived_report = _save_report(
                failure_report,
                archive_dir=args.archive_dir,
                latest_path=args.output,
            )
            print(f"Failure report saved: {archived_report}")
            try:
                screenshot_path = archived_report.with_name("failure.png")
                screenshot_path.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(
                    path=str(screenshot_path),
                    full_page=False,
                    mask=[
                        page.locator("table tbody"),
                        page.locator("input"),
                        page.locator("header"),
                        page.locator('[class*="profile" i]'),
                        page.locator('[class*="user" i]'),
                    ],
                )
                print(f"Failure screenshot: {screenshot_path}")
            except Exception as screenshot_error:
                print(f"Could not capture audit screenshot: {screenshot_error}")
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
