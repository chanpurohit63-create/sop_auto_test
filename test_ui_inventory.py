import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import audit_current_script
from audit_current_script import _findings


INVENTORY_PATH = (
    Path(__file__).resolve().parent
    / "current_script_scalping_inventory.json"
)


class CurrentScriptInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))

    def _dashboard_and_form(self):
        dashboard = json.loads(json.dumps(self.inventory["dashboard"]))
        form = json.loads(json.dumps(self.inventory["scalping_form"]))
        form["working_day_options"] = next(
            dropdown["observed_options"]
            for dropdown in form["react_dropdowns"]
            if dropdown["label"] == "Working Day"
        )
        return dashboard, form

    def test_inventory_covers_current_script_and_scalping(self):
        scope = self.inventory["scope"]
        self.assertEqual(scope["panel"], "Current Script")
        self.assertEqual(scope["strategy"], "Scalping Bot")
        self.assertEqual(
            self.inventory["dashboard"]["table_headers"][-3:],
            ["Unique Name", "Trade Execution", "Action"],
        )
        self.assertEqual(
            self.inventory["dashboard"]["strategy_tabs"],
            [
                "Scalping Bot",
                "Option Strategy Bot",
                "Pattern Bot",
                "ChartingPlatform Bot",
                "Golden Strategy Bot",
            ],
        )

    def test_mock_trade_is_recorded_and_live_trade_is_never_selected(self):
        execution = next(
            dropdown
            for dropdown in self.inventory["scalping_form"]["native_dropdowns"]
            if dropdown["id"] == "tradeexecution"
        )
        self.assertIn("Mock Trade", execution["options"])
        self.assertFalse(self.inventory["safety"]["live_trading_enabled"])
        self.assertFalse(self.inventory["safety"]["script_created"])

    def test_audit_reports_duplicate_working_day_dom_id(self):
        dashboard, form = self._dashboard_and_form()

        findings = _findings(dashboard, form, INVENTORY_PATH)

        self.assertEqual(
            [finding["id"] for finding in findings],
            ["duplicate-dom-id-multiSelection"],
        )
        self.assertEqual(findings[0]["observed_matches"], 2)

    def test_audit_flags_table_and_dropdown_drift(self):
        dashboard, form = self._dashboard_and_form()
        dashboard["table_headers"] = dashboard["table_headers"][:-1]
        native_dropdown = next(
            dropdown
            for dropdown in form["native_dropdowns"]
            if dropdown["id"] == "ttype"
        )
        native_dropdown["options"].remove("SELL")

        findings = _findings(dashboard, form, INVENTORY_PATH)
        finding_ids = {finding["id"] for finding in findings}

        self.assertIn("dashboard-drift-table_headers", finding_ids)
        self.assertIn("form-drift-ttype", finding_ids)

    def test_audit_flags_missing_form_field_and_time_picker(self):
        dashboard, form = self._dashboard_and_form()
        form["important_fields"].remove("bookingvalue")
        form["time_picker_count"] = 1

        findings = _findings(dashboard, form, INVENTORY_PATH)
        finding_ids = {finding["id"] for finding in findings}

        self.assertIn("form-drift-important-fields", finding_ids)
        self.assertIn("form-drift-time-pickers", finding_ids)

    def test_audit_reports_controls_without_accessible_labels(self):
        dashboard, form = self._dashboard_and_form()
        form["unlabelled_controls"] = [
            {
                "id": "react-select-input",
                "role": "combobox",
                "visible_label": "Exchange",
            }
        ]

        findings = _findings(dashboard, form, INVENTORY_PATH)

        finding = next(
            finding
            for finding in findings
            if finding["id"] == "form-controls-without-programmatic-label"
        )
        self.assertEqual(
            finding["observed_controls"][0]["visible_label"],
            "Exchange",
        )

    def test_audit_opens_form_through_dashboard_add_script_workflow(self):
        page = MagicMock()
        calls = []

        with (
            patch.object(
                audit_current_script,
                "navigate_to_current_scripts",
                side_effect=lambda *_: calls.append("current-script"),
            ),
            patch.object(
                audit_current_script,
                "_dashboard_inventory",
                side_effect=lambda _: calls.append("dashboard") or {},
            ),
            patch.object(
                audit_current_script,
                "open_add_script_form",
                side_effect=lambda *_: calls.append("add-script"),
            ),
            patch.object(
                audit_current_script,
                "_form_inventory",
                side_effect=lambda _: calls.append("form") or {},
            ),
            patch.object(audit_current_script, "_findings", return_value=[]),
        ):
            audit_current_script.audit(page)

        self.assertEqual(
            calls,
            ["current-script", "dashboard", "add-script", "form"],
        )

    def test_reports_are_archived_without_overwriting_prior_runs(self):
        first_report = {"run_id": "20261229_120000_000001", "findings": []}
        second_report = {"run_id": "20261229_120001_000002", "findings": []}
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            archive_dir = root / "runs"
            latest_path = root / "latest.json"

            first_archive = audit_current_script._save_report(
                first_report,
                archive_dir=archive_dir,
                latest_path=latest_path,
            )
            second_archive = audit_current_script._save_report(
                second_report,
                archive_dir=archive_dir,
                latest_path=latest_path,
            )

            self.assertTrue(first_archive.is_file())
            self.assertTrue(second_archive.is_file())
            self.assertTrue(latest_path.is_file())
            self.assertEqual(
                json.loads(first_archive.read_text())["run_id"],
                first_report["run_id"],
            )
            self.assertEqual(
                json.loads(second_archive.read_text())["run_id"],
                second_report["run_id"],
            )
            self.assertEqual(
                json.loads(latest_path.read_text())["run_id"],
                second_report["run_id"],
            )

    def test_diagnostic_sanitization_removes_tokens_and_url_queries(self):
        message = (
            "token=abc123 request failed at "
            "https://example.test/api/resource?account=private"
        )

        sanitized = audit_current_script._safe_diagnostic_message(message)

        self.assertNotIn("abc123", sanitized)
        self.assertNotIn("account=private", sanitized)
        self.assertIn("https://example.test/api/resource", sanitized)


if __name__ == "__main__":
    unittest.main()
