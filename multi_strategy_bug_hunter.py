import argparse
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from playwright.sync_api import expect

from navigation import open_add_script_form
from scalping_bug_hunter import (
    BugFinding,
    CaseOutcome,
    ScalpingTestCase,
    _attach_observers,
    _inspect_form_dom_bugs,
    _save_screenshot,
    check_live_trading_disabled,
    run_case,
    sanitize_endpoint,
)
from settings import APP_DIR


REPORT_DIR = APP_DIR / "audit_reports" / "multi_strategy_bug_hunter"
REPORT_JSON_PATH = REPORT_DIR / "multi_strategy_bug_report.json"
REPORT_MD_PATH = REPORT_DIR / "MULTI_STRATEGY_BUG_REPORT.md"

DISCOVERABLE_STRATEGIES = (
    "Option Strategy Bot",
    "Pattern Bot",
    "Golden Strategy Bot",
)
SAFETY_EXECUTION_KEYWORDS = ("tradeexecution", "trade_execution", "execution")


@dataclass
class StrategyDropdownAudit:
    strategy_name: str
    url: str = ""
    select_count: int = 0
    input_count: int = 0
    react_select_count: int = 0
    dropdowns: list[dict[str, Any]] = field(default_factory=list)
    dynamic_field_diffs: list[dict[str, Any]] = field(default_factory=list)
    api_events: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""


def build_deep_scalping_cases() -> list[ScalpingTestCase]:
    """Extended Scalping boundary/negative matrix built on verified selectors."""
    return [
        ScalpingTestCase(
            name="deep_negative_lot_minus_10",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "lot": "-10"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_decimal_lot_1_5",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "lot": "1.5"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_non_numeric_lot",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "lot": "abc"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_negative_max_profit",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "profit": "-1000"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_negative_target_bookingvalue",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "-25"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_negative_reentryvalue",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "reentryvalue": "-15"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_zero_trade_per_day",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "tradecount": "0"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_negative_trade_per_day",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "tradecount": "-3"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_negative_repetition_count",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "repeatationcount": "-2"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_negative_stepup",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "stepup": "-1"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_negative_increment_value",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "incrementvalue": "-5"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_inverted_risk_range",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "lowerrange": "500", "higherrange": "100"},
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_equal_entry_and_exit_time",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={
                "bookingvalue": "10",
                "entrytime": "10:00:00",
                "exittime": "10:00:00",
            },
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_exit_time_after_market_close",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={
                "bookingvalue": "10",
                "entrytime": "09:20:00",
                "exittime": "18:00:00",
            },
            expect_add_rejected=True,
        ),
        ScalpingTestCase(
            name="deep_saturday_only_working_day",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"bookingvalue": "10", "workingday": ["Saturday"]},
            expect_add_rejected=True,
        ),
    ]


def _is_execution_dropdown(select_info: dict[str, Any]) -> bool:
    haystack = (
        f"{select_info.get('id', '')} "
        f"{select_info.get('name', '')} "
        f"{select_info.get('label', '')}"
    ).casefold()
    return any(keyword in haystack for keyword in SAFETY_EXECUTION_KEYWORDS)


def _snapshot_form_structure(page) -> dict[str, Any]:
    return page.evaluate(
        """() => {
            const isVisible = (el) => {
                const style = window.getComputedStyle(el);
                const rect = el.getBoundingClientRect();
                return style.display !== "none" && style.visibility !== "hidden" && rect.width > 0 && rect.height > 0;
            };
            const clean = (s) => (s || "").replace(/\\s+/g, " ").trim();
            const labelFor = (el) => {
                if (el.labels && el.labels.length) {
                    return clean(Array.from(el.labels).map(l => l.innerText).join(" / "));
                }
                let p = el.parentElement;
                for (let i = 0; p && i < 4; i += 1) {
                    const labels = Array.from(p.querySelectorAll("label")).filter(isVisible);
                    if (labels.length === 1) return clean(labels[0].innerText);
                    p = p.parentElement;
                }
                return "";
            };
            const selects = Array.from(document.querySelectorAll("select"))
                .filter(isVisible)
                .map(sel => ({
                    id: sel.id || "",
                    name: sel.name || "",
                    label: labelFor(sel),
                    disabled: sel.disabled,
                    options: Array.from(sel.options).map(o => ({
                        label: clean(o.textContent),
                        value: o.value,
                        disabled: o.disabled,
                    })),
                }));
            const visibleFieldKeys = Array.from(
                document.querySelectorAll("input, select, textarea")
            )
                .filter(isVisible)
                .map(el => el.id || el.name || el.getAttribute("placeholder") || el.tagName.toLowerCase());
            const inputCount = Array.from(document.querySelectorAll("input, textarea")).filter(isVisible).length;
            const reactSelectCount = Array.from(document.querySelectorAll(".react-select__control")).filter(isVisible).length;
            return { selects, visibleFieldKeys, inputCount, reactSelectCount };
        }"""
    )


def audit_strategy_form_readonly(
    page,
    strategy_name: str,
    findings: list[BugFinding],
) -> StrategyDropdownAudit:
    """Open a strategy Add Script form and probe dropdown changes WITHOUT submitting."""
    audit = StrategyDropdownAudit(strategy_name=strategy_name)
    detach = _attach_observers(page, f"audit_{strategy_name}", findings, audit.api_events)
    try:
        check_live_trading_disabled(page)
        open_add_script_form(page, strategy_name)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(800)

        audit.url = sanitize_endpoint(page.url)
        snapshot = _snapshot_form_structure(page)
        audit.dropdowns = snapshot["selects"]
        audit.select_count = len(snapshot["selects"])
        audit.input_count = snapshot["inputCount"]
        audit.react_select_count = snapshot["reactSelectCount"]
        baseline_keys = set(snapshot["visibleFieldKeys"])

        _inspect_form_dom_bugs(page, f"audit_{strategy_name}", findings)

        for dropdown in snapshot["selects"]:
            if dropdown.get("disabled") or _is_execution_dropdown(dropdown):
                continue
            selector = (
                f"#{dropdown['id']}"
                if dropdown.get("id")
                else f'select[name="{dropdown["name"]}"]'
                if dropdown.get("name")
                else ""
            )
            if not selector:
                continue

            options = [
                opt for opt in dropdown.get("options", [])
                if opt.get("value") and not opt.get("disabled")
            ]
            if not options:
                findings.append(
                    BugFinding(
                        severity="MEDIUM",
                        category="EMPTY_DROPDOWN",
                        case_name=f"audit_{strategy_name}",
                        field=dropdown.get("id") or dropdown.get("label") or selector,
                        summary=(
                            f"Enabled dropdown '{dropdown.get('label') or selector}' "
                            f"on {strategy_name} has no selectable options."
                        ),
                    )
                )
                continue

            control = page.locator(selector).first
            for opt in options:
                try:
                    control.select_option(value=opt["value"])
                    page.wait_for_timeout(350)
                    after = _snapshot_form_structure(page)
                    after_keys = set(after["visibleFieldKeys"])
                    added = sorted(after_keys - baseline_keys)
                    removed = sorted(baseline_keys - after_keys)
                    if added or removed:
                        audit.dynamic_field_diffs.append(
                            {
                                "dropdown": dropdown.get("id") or dropdown.get("label"),
                                "option": opt["label"],
                                "added_fields": added,
                                "removed_fields": removed,
                            }
                        )
                except Exception as option_error:
                    shot = _save_screenshot(
                        page,
                        f"{strategy_name}_{dropdown.get('id', 'sel')}_{opt['label']}",
                    )
                    findings.append(
                        BugFinding(
                            severity="MEDIUM",
                            category="DROPDOWN_ERROR",
                            case_name=f"audit_{strategy_name}",
                            field=dropdown.get("id") or dropdown.get("label") or selector,
                            actual=opt["label"],
                            screenshot=shot,
                            summary=(
                                f"Selecting '{opt['label']}' in '{selector}' failed "
                                f"on {strategy_name}: {option_error}"
                            ),
                        )
                    )

        return audit
    except Exception as error:
        audit.error = str(error)
        shot = _save_screenshot(page, f"audit_{strategy_name}_error")
        findings.append(
            BugFinding(
                severity="HIGH",
                category="FLOW_ERROR",
                case_name=f"audit_{strategy_name}",
                summary=f"Could not audit {strategy_name} form: {error}",
                screenshot=shot,
            )
        )
        return audit
    finally:
        detach()


def render_markdown_report(
    strategy_audits: list[StrategyDropdownAudit],
    scalping_outcomes: list[CaseOutcome],
    findings: list[BugFinding],
    generated_at: str,
) -> str:
    lines = [
        "# Multi-Strategy Bug Hunter Report",
        "",
        f"- Generated (UTC): `{generated_at}`",
        f"- Read-only strategy form audits: **{len(strategy_audits)}**",
        f"- Deep Scalping boundary probes: **{len(scalping_outcomes)}**",
        f"- Total findings: **{len(findings)}** "
        f"(HIGH: {sum(f.severity == 'HIGH' for f in findings)}, "
        f"MEDIUM: {sum(f.severity == 'MEDIUM' for f in findings)}, "
        f"LOW: {sum(f.severity == 'LOW' for f in findings)})",
        "",
    ]

    if strategy_audits:
        lines.extend(
            [
                "## Read-Only Strategy Form Audits (Option / Pattern / Golden)",
                "",
                "| Strategy | URL | Selects | Inputs | React-Selects | Dynamic Diffs | Error |",
                "|---|---|---:|---:|---:|---:|---|",
            ]
        )
        for audit in strategy_audits:
            lines.append(
                f"| {audit.strategy_name} | `{audit.url or '-'}` | {audit.select_count} | "
                f"{audit.input_count} | {audit.react_select_count} | "
                f"{len(audit.dynamic_field_diffs)} | {audit.error or '-'} |"
            )
        lines.append("")

    if scalping_outcomes:
        lines.extend(
            [
                "## Deep Scalping Boundary Probes (Mock Trade Only)",
                "",
                "| Case | Status | Script | Cleaned Up |",
                "|---|---|---|---|",
            ]
        )
        for o in scalping_outcomes:
            lines.append(
                f"| `{o.name}` | **{o.status}** | `{o.unique_name or '-'}` | "
                f"{'Yes' if o.cleaned_up else 'No'} |"
            )
        lines.append("")

    lines.extend(["## Findings", ""])
    if not findings:
        lines.append("No anomalies detected.")
    else:
        for index, f in enumerate(findings, start=1):
            extra = []
            if f.field:
                extra.append(f"field=`{f.field}`")
            if f.endpoint:
                extra.append(f"endpoint=`{f.endpoint}`")
            if f.status_code is not None:
                extra.append(f"http={f.status_code}")
            suffix = f" ({', '.join(extra)})" if extra else ""
            lines.append(
                f"{index}. **[{f.severity}] `{f.category}`** in `{f.case_name}`{suffix}: {f.summary}"
            )
            if f.screenshot:
                lines.append(f"   - Screenshot: `{f.screenshot}`")
    return "\n".join(lines) + "\n"


def write_reports(
    strategy_audits: list[StrategyDropdownAudit],
    scalping_outcomes: list[CaseOutcome],
    findings: list[BugFinding],
) -> tuple[Path, Path]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).isoformat()
    payload = {
        "generated_at_utc": generated_at,
        "strategy_audits": [asdict(item) for item in strategy_audits],
        "scalping_outcomes": [asdict(item) for item in scalping_outcomes],
        "findings": [asdict(item) for item in findings],
    }
    REPORT_JSON_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    REPORT_MD_PATH.write_text(
        render_markdown_report(strategy_audits, scalping_outcomes, findings, generated_at),
        encoding="utf-8",
    )
    return REPORT_JSON_PATH, REPORT_MD_PATH


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Audit Option Strategy, Pattern, and Golden Strategy Add Script forms "
            "(read-only, no submission) and optionally run deep Scalping boundary "
            "validation probes (Mock Trade only)."
        )
    )
    parser.add_argument(
        "--audit-forms",
        action="store_true",
        help="Inspect Option Strategy, Pattern, and Golden Strategy forms without submitting.",
    )
    parser.add_argument(
        "--deep-scalping",
        action="store_true",
        help="Run extended negative/boundary Scalping probes (Mock Trade only, auto-cleanup).",
    )
    parser.add_argument(
        "--keep-scripts",
        action="store_true",
        help="Do not auto-delete any Scalping script accidentally created by a bypassed validation.",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Launch Chromium in visible mode.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned checks without logging in or modifying anything.",
    )
    args = parser.parse_args()

    run_audits = args.audit_forms or (not args.audit_forms and not args.deep_scalping)
    run_deep = args.deep_scalping or (not args.audit_forms and not args.deep_scalping)
    deep_cases = build_deep_scalping_cases() if run_deep else []

    if args.dry_run:
        if run_audits:
            print("Planned read-only strategy form audits (no submit):")
            for strategy in DISCOVERABLE_STRATEGIES:
                print(f"  - {strategy}")
        if run_deep:
            print(f"Planned deep Scalping boundary probes ({len(deep_cases)} cases):")
            for idx, case in enumerate(deep_cases, start=1):
                print(f"  {idx}. {case.name}: {case.add_fields}")
        return

    from playwright.sync_api import sync_playwright

    from login import login

    strategy_audits: list[StrategyDropdownAudit] = []
    scalping_outcomes: list[CaseOutcome] = []
    findings: list[BugFinding] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headed)
        page = browser.new_page()
        try:
            login(page)
            if run_audits:
                for strategy in DISCOVERABLE_STRATEGIES:
                    print(f"\n=== Read-only form audit: {strategy} ===")
                    strategy_audits.append(
                        audit_strategy_form_readonly(page, strategy, findings)
                    )
            if run_deep:
                for case in deep_cases:
                    print(f"\n=== Deep Scalping probe: {case.name} ===")
                    scalping_outcomes.append(
                        run_case(
                            page,
                            case,
                            findings=findings,
                            keep_scripts=args.keep_scripts,
                        )
                    )
        finally:
            browser.close()

    json_path, md_path = write_reports(strategy_audits, scalping_outcomes, findings)
    print(f"\nJSON report: {json_path}")
    print(f"Markdown report: {md_path}")
    print(f"Total findings: {len(findings)}")


if __name__ == "__main__":
    main()
