import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import multi_strategy_bug_hunter as multi


class MultiStrategyBugHunterTests(unittest.TestCase):
    def test_deep_scalping_cases_are_all_expecting_rejection(self):
        cases = multi.build_deep_scalping_cases()
        self.assertGreaterEqual(len(cases), 12)
        self.assertTrue(all(case.expect_add_rejected for case in cases))

    def test_is_execution_dropdown_protects_live_trade_switch(self):
        self.assertTrue(multi._is_execution_dropdown({"id": "tradeexecution", "label": "Trade Execution"}))
        self.assertTrue(multi._is_execution_dropdown({"id": "Trade_Execution", "name": ""}))
        self.assertFalse(multi._is_execution_dropdown({"id": "targetselection", "label": "Target Selection"}))

    def test_audit_strategy_form_readonly_flags_empty_dropdown_and_skips_execution(self):
        page = MagicMock()
        page.url = "https://soptools.tradestreet.in/#/user/newscript/option"
        snapshot_initial = {
            "selects": [
                {
                    "id": "tradeexecution",
                    "name": "tradeexecution",
                    "label": "Trade Execution",
                    "disabled": False,
                    "options": [
                        {"label": "Mock Trade", "value": "Mock Trade", "disabled": False},
                        {"label": "Live Trade", "value": "Live Trade", "disabled": False},
                    ],
                },
                {
                    "id": "strategytype",
                    "name": "strategytype",
                    "label": "Strategy Type",
                    "disabled": False,
                    "options": [],
                },
                {
                    "id": "mode",
                    "name": "mode",
                    "label": "Mode",
                    "disabled": False,
                    "options": [
                        {"label": "A", "value": "A", "disabled": False},
                    ],
                },
            ],
            "visibleFieldKeys": ["mode", "strategytype", "tradeexecution"],
            "inputCount": 2,
            "reactSelectCount": 1,
        }
        snapshot_after = {
            **snapshot_initial,
            "visibleFieldKeys": ["mode", "strategytype", "tradeexecution", "extra_field"],
        }
        mode_control = MagicMock()
        page.locator.return_value = MagicMock(first=mode_control)
        findings: list = []

        with (
            patch.object(multi, "check_live_trading_disabled"),
            patch.object(multi, "open_add_script_form"),
            patch.object(multi, "_snapshot_form_structure", side_effect=[snapshot_initial, snapshot_after]),
            patch.object(multi, "_inspect_form_dom_bugs", return_value=[]),
        ):
            audit = multi.audit_strategy_form_readonly(page, "Option Strategy Bot", findings)

        mode_control.select_option.assert_called_once_with(value="A")
        self.assertEqual(len(audit.dynamic_field_diffs), 1)
        self.assertEqual(audit.dynamic_field_diffs[0]["added_fields"], ["extra_field"])
        self.assertTrue(any(f.category == "EMPTY_DROPDOWN" for f in findings))

    def test_write_reports_outputs_json_and_markdown(self):
        audits = [
            multi.StrategyDropdownAudit(
                strategy_name="Pattern Bot",
                url="/#/user/newscript/pattern",
                select_count=3,
                input_count=6,
                react_select_count=2,
            )
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            with (
                patch.object(multi, "REPORT_DIR", tmp),
                patch.object(multi, "REPORT_JSON_PATH", tmp / "report.json"),
                patch.object(multi, "REPORT_MD_PATH", tmp / "report.md"),
            ):
                json_path, md_path = multi.write_reports(audits, [], [])
                payload = json.loads(json_path.read_text(encoding="utf-8"))
                markdown = md_path.read_text(encoding="utf-8")

        self.assertEqual(payload["strategy_audits"][0]["strategy_name"], "Pattern Bot")
        self.assertIn("Pattern Bot", markdown)
        self.assertIn("Multi-Strategy Bug Hunter Report", markdown)


if __name__ == "__main__":
    unittest.main()
