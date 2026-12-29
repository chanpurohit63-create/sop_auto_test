import json
import tempfile
import unittest
from pathlib import Path

import audit_application


class ApplicationAuditTests(unittest.TestCase):
    def test_module_routes_cover_all_sidebar_modules(self):
        inventory_path = (
            Path(__file__).resolve().parent / "application_inventory.json"
        )
        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        route_names = {name for name, _route, _heading in audit_application.MODULE_ROUTES}
        inventory_names = {
            module["name"]
            for module in inventory["modules"]
            if module["name"] != "Current Script"
        }

        self.assertEqual(route_names, inventory_names)
        self.assertEqual(len(route_names), 14)

    def test_state_changing_actions_are_blocked(self):
        for action in (
            "Add",
            "Submit",
            "Continue",
            "FIRE SIMULATOR",
            "Live Trading On",
            "Add Ticket",
            "Purchase",
        ):
            with self.subTest(action=action):
                with self.assertRaises(ValueError):
                    audit_application._assert_navigation_only(action)

    def test_state_changing_action_embedded_in_description_is_blocked(self):
        with self.assertRaises(ValueError):
            audit_application._assert_navigation_only(
                "Accidental click on FIRE SIMULATOR button"
            )

    def test_navigation_actions_are_allowlisted_by_description(self):
        for action in (
            "Sidebar navigation to #/user/tradehistory",
            "Dashboard tab Current Script",
            "Current Script strategy tab Scalping Bot",
            "Backtest read-only view Usage Logs",
        ):
            with self.subTest(action=action):
                audit_application._assert_navigation_only(action)

    def test_only_approved_script_forms_can_be_opened_without_submission(self):
        self.assertIn("Scalping Bot", audit_application.FORM_STRATEGIES)
        self.assertIn("Option Strategy Bot", audit_application.FORM_STRATEGIES)
        self.assertIn("Pattern Bot", audit_application.FORM_STRATEGIES)
        self.assertIn("Golden Strategy Bot", audit_application.FORM_STRATEGIES)
        self.assertNotIn("ChartingPlatform Bot", audit_application.FORM_STRATEGIES)

    def test_safe_path_redacts_account_ids_and_query_values(self):
        path = audit_application._safe_path(
            "https://example.test/backend/Dashboard/private-account"
            "?token=hidden"
        )
        self.assertEqual(path, "/backend/Dashboard/{account}")
        self.assertNotIn("private-account", path)
        self.assertNotIn("hidden", path)

    def test_diagnostic_sanitization_removes_tokens_and_url_queries(self):
        message = (
            "token=abc123 at "
            "https://example.test/api/resource?account=private"
        )
        sanitized = audit_application._safe_message(message)
        self.assertNotIn("abc123", sanitized)
        self.assertNotIn("account=private", sanitized)
        self.assertIn("https://example.test/api/resource", sanitized)

    def test_non_numeric_module_route_maps_to_partial_when_content_unverified(self):
        status, note = audit_application._snapshot_status(
            {
                "route": "#/user/technical/pattern",
                "headings": [],
                "tabs": [],
                "controls": [],
                "tables": [],
                "status_messages": [],
            },
            None,
            "#/user/technical/pattern",
        )
        self.assertEqual(status, "partial")
        self.assertIn("no verified heading", note)

    def test_report_archive_preserves_runs_and_writes_latest_and_markdown(self):
        report = {
            "run_id": "20261229_120000_000001",
            "observed_at": "2026-12-29T12:00:00+05:30",
            "modules": [
                {
                    "module": "Dashboard",
                    "status": "passed",
                    "snapshot": {
                        "headings": [],
                        "status_messages": [],
                        "tables": [],
                    },
                }
            ],
            "dashboard_tabs": [],
            "current_script_strategies": [],
            "read_only_filter_tests": [
                {
                    "module": "Current Script",
                    "test": "unique search term produces no-match state",
                    "status": "passed",
                    "no_match_state_visible": True,
                    "filter_restored": True,
                }
            ],
            "non_submitting_forms": [],
            "backtest_views": [],
            "diagnostics": {
                "page_errors": [],
                "console_errors": [],
                "failed_requests": [],
                "server_errors": [],
            },
            "safety": {
                "state_changing_requests_observed": [],
            },
            "screenshots": [],
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            archive = root / "runs"
            latest = root / "latest.json"
            markdown = root / "report.md"

            archived = audit_application._save_report(
                report,
                archive_dir=archive,
                latest_path=latest,
                markdown_path=markdown,
            )

            self.assertTrue(archived.is_file())
            self.assertTrue(latest.is_file())
            self.assertTrue(markdown.is_file())
            self.assertEqual(
                json.loads(archived.read_text(encoding="utf-8"))["run_id"],
                report["run_id"],
            )
            self.assertIn(
                "Read-Only Test Execution Report",
                markdown.read_text(encoding="utf-8"),
            )


if __name__ == "__main__":
    unittest.main()
