import unittest
from unittest.mock import MagicMock, patch

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

import edit_script as edit_module


class EditScriptTests(unittest.TestCase):
    def setUp(self):
        self.expect_patch = patch.object(edit_module, "expect", return_value=MagicMock())
        self.expect_patch.start()
        self.addCleanup(self.expect_patch.stop)

    def test_rejects_empty_unique_name(self):
        with self.assertRaisesRegex(ValueError, "unique_name is required"):
            edit_module.edit_script(MagicMock(), "   ", {"lot": "2"})

    def test_rejects_readonly_field(self):
        with self.assertRaisesRegex(ValueError, "disabled/read-only"):
            edit_module._validate_updates({"group": "NEW_NAME"})

    def test_rejects_changing_trade_execution_to_live_trade(self):
        with self.assertRaisesRegex(ValueError, "Mock Trade"):
            edit_module._validate_updates({"tradeexecution": "Live Trade"})

    def test_rejects_unknown_field_and_invalid_weekday(self):
        with self.assertRaisesRegex(ValueError, "Unknown or unsupported"):
            edit_module._validate_updates({"nonexistent": "1"})
        with self.assertRaisesRegex(ValueError, "Unsupported workingday"):
            edit_module._validate_updates({"workingday": ["Funday"]})

    def test_fails_clearly_when_edit_option_missing_for_continue_row(self):
        page = MagicMock()
        empty = MagicMock()
        empty.count.return_value = 0
        popup = MagicMock()
        popup.locator.return_value = empty

        def page_locator(selector: str):
            if selector == 'div[style*="z-index: 99999"]':
                return MagicMock(last=popup)
            return empty

        page.locator.side_effect = page_locator

        with self.assertRaisesRegex(AssertionError, "Discontinue"):
            edit_module._click_edit_option(page, "YAS_NIFTY_mly_Ft_192337")

    def test_compare_values_detects_reverted_exitday_and_workingday(self):
        expected = {
            "lot": "2",
            "exitday": "Delivery",
            "workingday": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
        }
        actual = {
            "lot": "2",
            "exitday": "Intraday",
            "workingday": ["Friday", "Thursday", "Wednesday", "Tuesday", "Monday"],
        }
        mismatches = edit_module._compare_values(expected, actual)
        self.assertEqual(mismatches, {"exitday": ("Delivery", "Intraday")})

    def test_submit_edit_form_handles_auto_closing_popup(self):
        page = MagicMock()
        update_button = MagicMock()
        page.get_by_role.return_value = update_button

        ok_button = MagicMock()
        ok_button.count.return_value = 1
        ok_button.is_visible.return_value = True
        ok_button.click.side_effect = PlaywrightTimeoutError("auto-dismissed")

        dialog = MagicMock()
        dialog.inner_text.return_value = "Script Added !\nScript is successfully Updated"
        dialog.get_by_role.return_value = MagicMock(first=ok_button)

        dialog_locator = MagicMock()
        dialog_locator.count.return_value = 1
        dialog_locator.first = dialog
        page.locator.return_value = dialog_locator

        with patch.object(edit_module, "wait_after_script_action") as mock_wait:
            edit_module._submit_edit_form(page)

        update_button.click.assert_called_once()
        ok_button.click.assert_called_once_with(timeout=2000)
        page.wait_for_url.assert_called_once_with(edit_module.DASHBOARD_URL, timeout=15000)
        mock_wait.assert_called_once_with(page, "update")

    def test_edit_script_happy_path_reports_mismatch_and_continues(self):
        target_name = "YAS_NIFTY_mly_Ft_192337"
        updates = {"lot": "2", "exitday": "Delivery"}
        page = MagicMock()

        form_exec = MagicMock()
        form_exec.input_value.return_value = "Mock Trade"
        page.locator.return_value = form_exec

        row = MagicMock()
        with (
            patch.object(edit_module, "navigate_to_current_scripts"),
            patch.object(edit_module, "_find_script_row", return_value=row),
            patch.object(edit_module, "_dashboard_action_table", return_value=(MagicMock(), 7, 8, 9)),
            patch.object(edit_module, "_verify_mock_trade"),
            patch.object(edit_module, "_ensure_discontinue_state", return_value=row),
            patch.object(edit_module, "_open_action_menu"),
            patch.object(edit_module, "_click_edit_option"),
            patch.object(edit_module, "_apply_updates") as mock_apply,
            patch.object(edit_module, "_submit_edit_form") as mock_submit,
            patch.object(
                edit_module,
                "_read_form_values",
                return_value={"lot": "2", "exitday": "Intraday"},
            ),
            patch.object(edit_module, "_continue_row_after_edit") as mock_continue,
            patch.object(edit_module, "IMAGES_DIR") as mock_images_dir,
        ):
            mock_images_dir.__truediv__.return_value = "after_script_edit.png"
            result = edit_module.edit_script(page, target_name, updates)

        mock_apply.assert_called_once_with(page, updates)
        mock_submit.assert_called_once_with(page)
        mock_continue.assert_called_once_with(
            page, target_name, edit_module.STRATEGY_TAB, verify_mock_trade=True
        )
        self.assertEqual(result.mismatches, {"exitday": ("Delivery", "Intraday")})
        self.assertTrue(result.continued)

    def test_edit_script_refuses_live_trade_in_form(self):
        target_name = "LIVE_NIFTY_mly_Ft_999999"
        page = MagicMock()
        form_exec = MagicMock()
        form_exec.input_value.return_value = "Live Trade"
        page.locator.return_value = form_exec

        row = MagicMock()
        with (
            patch.object(edit_module, "navigate_to_current_scripts"),
            patch.object(edit_module, "_find_script_row", return_value=row),
            patch.object(edit_module, "_dashboard_action_table", return_value=(MagicMock(), 7, 8, 9)),
            patch.object(edit_module, "_verify_mock_trade"),
            patch.object(edit_module, "_ensure_discontinue_state", return_value=row),
            patch.object(edit_module, "_open_action_menu"),
            patch.object(edit_module, "_click_edit_option"),
            patch.object(edit_module, "_apply_updates") as mock_apply,
            patch.object(edit_module, "IMAGES_DIR"),
        ):
            with self.assertRaisesRegex(AssertionError, "not 'Mock Trade'"):
                edit_module.edit_script(page, target_name, {"lot": "2"})

        mock_apply.assert_not_called()

    def test_parse_set_pairs(self):
        parsed = edit_module._parse_set_pairs(["lot=2", " bookingvalue = 5 "])
        self.assertEqual(parsed, {"lot": "2", "bookingvalue": "5"})


if __name__ == "__main__":
    unittest.main()
