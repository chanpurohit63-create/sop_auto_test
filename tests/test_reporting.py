"""Tests for HTML/JSON report generator and thin page-object wrappers."""

import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from pages.dashboard_page import DashboardPage
from pages.login_page import LoginPage
from pages.strategy_page import StrategyPage
from utils.report_generator import TestCaseReport, summarize_reports, write_reports


pytestmark = pytest.mark.offline


def test_report_generator_outputs_pass_fail_blocked_and_escapes_html(tmp_path: Path):
    """Verify JSON & HTML reports support PASS/FAIL/BLOCKED and safely escape text."""
    cases = [
        TestCaseReport(
            test_case_id="TC-001",
            scenario="BUY Target calc",
            preconditions="Offline",
            steps=["Compute Target"],
            expected_result="509",
            actual_result="509",
            status="PASS",
        ),
        TestCaseReport(
            test_case_id="TC-002",
            scenario="Negative lot check <script>alert(1)</script>",
            preconditions="Mock Trade",
            steps=["Submit lot=-1"],
            expected_result="Rejected",
            actual_result="Accepted",
            status="FAIL",
            bug_description="BUG-001",
        ),
        TestCaseReport(
            test_case_id="TC-003",
            scenario="Live Option Chain check",
            preconditions="Live session",
            steps=["Open Option Chain"],
            expected_result="Strikes loaded",
            actual_result="Live tests disabled",
            status="BLOCKED",
        ),
    ]
    assert summarize_reports(cases) == {"total": 3, "pass": 1, "fail": 1, "blocked": 1}

    json_path, html_path = write_reports(cases, output_dir=tmp_path, base_name="sample")
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    html_text = html_path.read_text(encoding="utf-8")

    assert payload["summary"] == {"total": 3, "pass": 1, "fail": 1, "blocked": 1}
    assert "<script>alert(1)</script>" not in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
    assert "BLOCKED" in html_text


def test_page_objects_delegate_to_existing_modules():
    """Confirm LoginPage, DashboardPage, and StrategyPage wrap existing modules."""
    page = MagicMock()
    with (
        patch("pages.login_page.login_module.login") as mock_login,
        patch("pages.dashboard_page.navigation_module.navigate_to_current_scripts") as mock_nav,
        patch("pages.dashboard_page.delete_module.delete_script") as mock_delete,
        patch("pages.strategy_page.add_module.add_script", return_value="AUTO_1") as mock_add,
        patch("pages.strategy_page.edit_module.edit_script") as mock_edit,
    ):
        LoginPage(page).sign_in(timeout_seconds=30)
        DashboardPage(page).go_to_current_scripts("Scalping Bot")
        DashboardPage(page).delete_mock_script("AUTO_1")
        created = StrategyPage(page).add_mock_script("BUY", Decimal("10"))
        StrategyPage(page).edit_mock_script("AUTO_1", {"lot": "2"})

    mock_login.assert_called_once_with(page, timeout_seconds=30)
    mock_nav.assert_called_once_with(page, "Scalping Bot")
    mock_delete.assert_called_once()
    assert created == "AUTO_1"
    mock_add.assert_called_once()
    mock_edit.assert_called_once()
