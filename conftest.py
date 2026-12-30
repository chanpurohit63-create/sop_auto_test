from pathlib import Path

import pytest

from utils.report_generator import generate_reports


def pytest_configure(config):
    config._sop_test_cases = {}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when not in {"setup", "call", "teardown"}:
        return
    cases = item.config._sop_test_cases
    case = cases.setdefault(
        item.nodeid,
        {"case_id": item.nodeid, "name": item.name, "status": "PASS", "details": {}},
    )
    if report.skipped:
        case["status"] = "BLOCKED"
        case["details"]["reason"] = str(report.longrepr)
    elif report.failed:
        case["status"] = "FAIL"
        case["details"]["failure"] = str(report.longrepr)


def pytest_sessionfinish(session, exitstatus):
    output = Path(__file__).resolve().parent / "reports"
    generate_reports(list(session.config._sop_test_cases.values()), output)
