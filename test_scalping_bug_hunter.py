import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import scalping_bug_hunter as hunter


class ScalpingBugHunterTests(unittest.TestCase):
    def test_default_cases_cover_all_five_target_selections(self):
        cases = hunter.build_default_cases()
        targets = {case.target_selection for case in cases}
        self.assertEqual(
            targets,
            {
                "Fixed Target",
                "Entry Wise Target",
                "Average Target",
                "Entry Wise SL",
                "Single",
            },
        )
        self.assertTrue(all(not case.expect_add_rejected for case in cases))

    def test_quick_and_validation_cases(self):
        quick = hunter.build_default_cases(quick=True)
        self.assertLess(len(quick), len(hunter.build_default_cases()))
        with_validation = hunter.build_default_cases(quick=True, probe_validation=True)
        rejected = [case for case in with_validation if case.expect_add_rejected]
        self.assertGreaterEqual(len(rejected), 4)

    def test_sanitize_endpoint_redacts_account_and_query(self):
        url = "https://soptools.tradestreet.in/backend/Dashboard/yashika?token=secret"
        self.assertEqual(hunter.sanitize_endpoint(url), "/backend/Dashboard/{redacted}")

        edit_url = "https://soptools.tradestreet.in/backend/ScalpUpdatescript"
        self.assertEqual(hunter.sanitize_endpoint(edit_url), "/backend/ScalpUpdatescript")

    def test_check_live_trading_disabled_aborts_when_active(self):
        page = MagicMock()
        live_on = MagicMock()
        live_on.count.return_value = 1
        live_on.first.evaluate.return_value = True
        page.locator.return_value = live_on

        with self.assertRaisesRegex(RuntimeError, "Live Trading appears to be ON"):
            hunter.check_live_trading_disabled(page)

    def test_check_missing_api_keys_flags_omitted_exitday(self):
        findings: list[hunter.BugFinding] = []
        api_events = [
            {
                "endpoint": "/backend/ScalpUpdatescript",
                "status": 200,
                "data_keys": ["bookingvalue", "lot", "tstype"],
            }
        ]
        hunter._check_missing_api_keys(
            api_events,
            "ScalpUpdatescript",
            {"lot": "2", "exitday": "Delivery"},
            "case_1",
            findings,
        )
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].category, "API_CONTRACT")
        self.assertEqual(findings[0].field, "exitday")

    def test_record_mismatches_creates_high_silent_revert_findings(self):
        findings: list[hunter.BugFinding] = []
        hunter._record_mismatches(
            findings,
            "fixed_target_buy_point",
            "EDIT",
            {"exitday": ("Delivery", "Intraday")},
            "shot.png",
        )
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].severity, "HIGH")
        self.assertEqual(findings[0].category, "SILENT_REVERT")
        self.assertEqual(findings[0].expected, "Delivery")
        self.assertEqual(findings[0].actual, "Intraday")

    def test_write_reports_creates_json_and_markdown(self):
        outcomes = [
            hunter.CaseOutcome(
                name="fixed_target_buy_point",
                status="BUG_FOUND",
                unique_name="YAS_NIFTY_mly_Ft_000001",
                target_selection="Fixed Target",
                trade_side="BUY",
                edit_mismatches={"exitday": ("Delivery", "Intraday")},
                cleaned_up=True,
            )
        ]
        findings = [
            hunter.BugFinding(
                severity="HIGH",
                category="SILENT_REVERT",
                case_name="fixed_target_buy_point",
                field="exitday",
                expected="Delivery",
                actual="Intraday",
                summary="[EDIT] Field 'exitday' reverted.",
            )
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            with (
                patch.object(hunter, "REPORT_DIR", tmp),
                patch.object(hunter, "REPORT_JSON_PATH", tmp / "report.json"),
                patch.object(hunter, "REPORT_MD_PATH", tmp / "report.md"),
            ):
                json_path, md_path = hunter.write_reports(outcomes, findings)
                payload = json.loads(json_path.read_text(encoding="utf-8"))
                markdown = md_path.read_text(encoding="utf-8")

        self.assertEqual(payload["outcomes"][0]["status"], "BUG_FOUND")
        self.assertEqual(payload["findings"][0]["field"], "exitday")
        self.assertIn("SILENT_REVERT", markdown)
        self.assertIn("YAS_NIFTY_mly_Ft_000001", markdown)

    def test_wait_for_edit_form_hydrated_waits_until_dropdowns_populated(self):
        page = MagicMock()
        state = {"ticks": 0}

        def locator_for(selector: str):
            loc = MagicMock()
            loc.count.return_value = 1
            loc.first.is_visible.return_value = True
            loc.first.input_value.side_effect = lambda: "Point" if state["ticks"] >= 1 else ""
            return loc

        def wait_side_effect(_ms: int):
            state["ticks"] += 1

        page.locator.side_effect = locator_for
        page.wait_for_timeout.side_effect = wait_side_effect

        hunter._wait_for_edit_form_hydrated(page, timeout_ms=2000)

        self.assertGreaterEqual(state["ticks"], 1)

    def test_handle_add_rejection_detects_script_added_popup_before_redirect(self):
        case = hunter.ScalpingTestCase(
            name="validation_negative_lot_should_reject",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"lot": "-1"},
            expect_add_rejected=True,
        )
        page = MagicMock()
        page.url = "https://soptools.tradestreet.in/#/user/newscript/scalping"
        dialog = MagicMock()
        dialog.count.return_value = 1
        dialog.first.inner_text.return_value = "Script Added !\nScript has been added successfully"
        page.locator.return_value = dialog
        outcome = hunter.CaseOutcome(
            name=case.name,
            status="PASS",
            api_events=[
                {
                    "method": "POST",
                    "endpoint": "/backend/ScalpingAddscript",
                    "status": 200,
                    "api_status": True,
                    "message": "Script has been added successfully",
                }
            ],
        )
        findings: list[hunter.BugFinding] = []

        with (
            patch.object(hunter, "_dismiss_result_dialog"),
            patch.object(hunter, "_save_screenshot", return_value="neg_lot.png"),
        ):
            hunter._handle_add_rejection_check(page, case, "TEST_NEG_LOT", findings, outcome)

        self.assertEqual(outcome.status, "BUG_FOUND")
        self.assertEqual(outcome.unique_name, "TEST_NEG_LOT")
        self.assertTrue(any(f.category == "VALIDATION_BYPASS" for f in findings))

    def test_run_case_catches_validation_bypass_and_cleans_up(self):
        case = hunter.ScalpingTestCase(
            name="validation_zero_lot_should_reject",
            target_selection="Fixed Target",
            trade_side="BUY",
            add_fields={"lot": "0"},
            expect_add_rejected=True,
        )
        page = MagicMock()
        page.url = "https://soptools.tradestreet.in/#/user/dashboard"
        unique_input = MagicMock()
        unique_input.input_value.return_value = "TEST_ZERO_LOT"
        unique_input.count.return_value = 0
        page.locator.return_value = MagicMock(first=unique_input, count=MagicMock(return_value=0))
        findings: list[hunter.BugFinding] = []

        with (
            patch.object(hunter, "check_live_trading_disabled"),
            patch.object(hunter, "open_add_script_form"),
            patch.object(hunter, "_select_expiry"),
            patch.object(hunter, "_select_required_dropdown"),
            patch.object(hunter, "_inspect_form_dom_bugs", return_value=["lot"]),
            patch.object(hunter, "_fill_visible_field", return_value=True),
            patch.object(hunter, "_enforce_mock_trade"),
            patch.object(hunter, "_dismiss_result_dialog"),
            patch.object(hunter, "_save_screenshot", return_value="bypass.png"),
            patch.object(hunter, "expect", return_value=MagicMock()),
            patch.object(hunter, "delete_script") as mock_delete,
        ):
            outcome = hunter.run_case(page, case, findings=findings)

        self.assertEqual(outcome.status, "BUG_FOUND")
        self.assertTrue(outcome.cleaned_up)
        mock_delete.assert_called_once_with(page, "TEST_ZERO_LOT", hunter.STRATEGY_TAB)
        self.assertTrue(any(f.category == "VALIDATION_BYPASS" for f in findings))


if __name__ == "__main__":
    unittest.main()
