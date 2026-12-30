"""Pytest configuration, live-test safety gate, and HTML/JSON report collector."""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.report_generator import TestCaseReport, write_reports


REPORTS_DIR = ROOT_DIR / "reports"
SCREENSHOTS_DIR = REPORTS_DIR / "screenshots"
FAILURES_DIR = REPORTS_DIR / "failures"
LOGS_DIR = REPORTS_DIR / "execution_logs"

_COLLECTED_CASES: list[TestCaseReport] = []


def pytest_configure(config: pytest.Config) -> None:
    _COLLECTED_CASES.clear()


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.get_closest_marker("live") is not None:
        if os.getenv("SOPTOOLS_RUN_LIVE") != "1":
            pytest.skip(
                "BLOCKED: Live SOPTools tests are disabled by default. "
                "Set SOPTOOLS_RUN_LIVE=1 after explicit Mock Trade approval."
            )


def _extract_meta(item: pytest.Item) -> dict[str, Any]:
    docstring = (item.function.__doc__ or "").strip() if hasattr(item, "function") else ""
    first_line = docstring.splitlines()[0].strip() if docstring else item.name
    meta = {
        "test_case_id": item.nodeid.split("::")[-1],
        "scenario": first_line,
        "preconditions": (
            "Authorized Mock Trade session and Live Trading Off."
            if item.get_closest_marker("live")
            else "Offline execution using Decimal validators and baseline test data."
        ),
        "steps": ["Execute automated test assertions."],
        "expected_result": "All assertions pass without unexpected discrepancies.",
    }
    override = getattr(item, "_qa_meta", None)
    if isinstance(override, dict):
        meta.update(override)
    return meta


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    outcome = yield
    report = outcome.get_result()

    if report.when == "setup" and report.skipped:
        meta = _extract_meta(item)
        reason = str(report.longrepr[2]) if isinstance(report.longrepr, tuple) and len(report.longrepr) >= 3 else str(report.longrepr)
        _COLLECTED_CASES.append(
            TestCaseReport(
                test_case_id=meta["test_case_id"],
                scenario=meta["scenario"],
                preconditions=meta["preconditions"],
                steps=list(meta["steps"]),
                expected_result=meta["expected_result"],
                actual_result=reason,
                status="BLOCKED",
                bug_description="",
            )
        )
        return

    if report.when != "call":
        return

    meta = _extract_meta(item)
    if report.passed:
        status = "PASS"
        actual = meta.get("actual_result", "Assertions passed.")
        bug_desc = ""
    elif report.skipped:
        status = "BLOCKED"
        actual = (
            str(report.longrepr[2])
            if isinstance(report.longrepr, tuple) and len(report.longrepr) >= 3
            else str(report.longrepr)
        )
        bug_desc = ""
    else:
        status = "FAIL"
        actual = str(report.longreprtext).splitlines()[-1] if report.longreprtext else "Test failed."
        bug_desc = actual

    _COLLECTED_CASES.append(
        TestCaseReport(
            test_case_id=meta["test_case_id"],
            scenario=meta["scenario"],
            preconditions=meta["preconditions"],
            steps=list(meta["steps"]),
            expected_result=meta["expected_result"],
            actual_result=actual,
            status=status,
            bug_description=bug_desc,
            screenshot_path=meta.get("screenshot_path", ""),
        )
    )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if not _COLLECTED_CASES:
        return
    for folder in (SCREENSHOTS_DIR, FAILURES_DIR, LOGS_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    write_reports(
        _COLLECTED_CASES,
        output_dir=REPORTS_DIR,
        base_name="soptools_qa_report",
        title="SOPTools QA Automation & Trade Validation Report",
    )


@pytest.fixture
def report_output_dir(tmp_path: Path) -> Path:
    """Temporary output directory fixture for report generator tests."""
    return tmp_path


@pytest.fixture
def qa_meta(request: pytest.FixtureRequest):
    """Helper fixture allowing tests to enrich HTML/JSON report rows."""
    def _set(**kwargs: Any) -> None:
        current = dict(getattr(request.node, "_qa_meta", {}) or {})
        current.update(kwargs)
        request.node._qa_meta = current
    return _set
