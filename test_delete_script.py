import unittest
from unittest.mock import MagicMock, patch

import delete_script as delete_module
import navigation as navigation_module


def _make_row(values: list[str], *, has_menu_button: bool = True):
    row = MagicMock()
    cells = [MagicMock() for _ in values]
    for cell, text in zip(cells, values):
        cell.inner_text.return_value = text

    cells_locator = MagicMock()
    cells_locator.count.return_value = len(cells)
    cells_locator.nth.side_effect = lambda index: cells[index]

    menu_button = MagicMock()
    menu_button_locator = MagicMock()
    menu_button_locator.count.return_value = 1 if has_menu_button else 0
    menu_button_locator.first = menu_button
    cells[-1].locator.return_value = menu_button_locator

    row.locator.return_value = cells_locator

    trading_text = values[1] if len(values) > 1 else ""
    continue_button = MagicMock()
    continue_button.count.return_value = 1 if trading_text.casefold() == "continue" else 0
    discontinue_button = MagicMock()
    discontinue_button.count.return_value = 1 if trading_text.casefold() == "discontinue" else 0

    def row_get_by_role(role: str, **kwargs):
        name = kwargs.get("name")
        if role == "button" and name is not None:
            if name.pattern == r"^Continue$":
                return continue_button
            if name.pattern == r"^Discontinue$":
                return discontinue_button
        return MagicMock(count=MagicMock(return_value=0))

    row.get_by_role.side_effect = row_get_by_role
    return row, menu_button


def _make_table(headers: list[str], rows: list):
    table = MagicMock()
    head_locator = MagicMock()
    head_locator.all_inner_texts.return_value = headers
    tbody_locator = MagicMock()
    tbody_locator.all.return_value = rows

    def table_locator(selector: str):
        if selector == "thead th":
            return head_locator
        if selector == "tbody tr":
            return tbody_locator
        raise AssertionError(f"Unexpected table selector: {selector}")

    table.locator.side_effect = table_locator
    return table


HEADERS = [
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


class DeleteScriptTests(unittest.TestCase):
    def setUp(self):
        self.expect_patch = patch.object(delete_module, "expect", return_value=MagicMock())
        self.expect_patch.start()
        self.addCleanup(self.expect_patch.stop)

    def test_delete_script_happy_path(self):
        target_name = "YAS_NIFTY_mly_Ft_123456"
        row, menu_button = _make_row(
            ["1", "Discontinue", "NIFTY", "-", "Monthly", "Strike", "Fixed Target", target_name, "Mock Trade", ""]
        )
        table_with_row = _make_table(HEADERS, [row])
        table_empty = _make_table(HEADERS, [])

        page = MagicMock()
        popup_menu = MagicMock()
        delete_option = MagicMock()
        delete_option.count.return_value = 1
        delete_option.first.is_visible.return_value = True
        popup_menu.locator.return_value = delete_option

        confirmation = MagicMock()
        confirmation.inner_text.return_value = "Are you sure?\nYou won't be able to revert this!"
        confirm_button = MagicMock()
        confirm_button.inner_text.return_value = "Yes"
        confirmation.locator.return_value = confirm_button

        result_dialog = MagicMock()
        result_dialog.count.return_value = 0

        next_page = MagicMock()
        next_page.count.return_value = 1
        next_page.is_disabled.return_value = True

        table_state = {"current": table_with_row}

        def page_locator(selector: str):
            loc = MagicMock()
            if selector == "table":
                loc.all.side_effect = lambda: [table_state["current"]]
            elif selector == 'div[style*="z-index: 99999"]':
                loc.last = popup_menu
            elif selector == ".swal2-popup:visible":
                # First call is confirmation dialog, second call is optional result dialog.
                if confirmation.locator.called:
                    return result_dialog
                return confirmation
            else:
                loc.count.return_value = 0
            return loc

        def page_get_by_role(role: str, **kwargs):
            if role == "button" and kwargs.get("name") == "Next Page":
                return next_page
            return MagicMock(count=MagicMock(return_value=0))

        page.locator.side_effect = page_locator
        page.get_by_role.side_effect = page_get_by_role

        def confirm_side_effect():
            table_state["current"] = table_empty

        confirm_button.click.side_effect = confirm_side_effect

        with (
            patch.object(delete_module, "navigate_to_current_scripts") as mock_navigate,
            patch.object(delete_module, "IMAGES_DIR") as mock_images_dir,
        ):
            mock_images_dir.__truediv__.return_value = "after_script_delete.png"
            delete_module.delete_script(page, target_name)

        self.assertEqual(mock_navigate.call_count, 2)
        menu_button.scroll_into_view_if_needed.assert_called_once()
        menu_button.click.assert_called_once()
        delete_option.first.click.assert_called_once()
        confirm_button.click.assert_called_once()
        page.screenshot.assert_called_once()

    def test_refuses_non_mock_trade_script(self):
        target_name = "LIVE_NIFTY_mly_Ft_999999"
        row, menu_button = _make_row(
            ["1", "Discontinue", "NIFTY", "-", "Monthly", "Strike", "Fixed Target", target_name, "Live Trade", ""]
        )
        page = MagicMock()

        with (
            patch.object(delete_module, "navigate_to_current_scripts"),
            patch.object(delete_module, "_find_script_row", return_value=row),
            patch.object(delete_module, "_dashboard_action_table", return_value=(MagicMock(), 7, 8, 9)),
            patch.object(delete_module, "IMAGES_DIR"),
        ):
            with self.assertRaisesRegex(AssertionError, "not 'Mock Trade'"):
                delete_module.delete_script(page, target_name)

        menu_button.click.assert_not_called()

    def test_fails_clearly_when_delete_option_missing_for_continue_row(self):
        page = MagicMock()
        popup_menu = MagicMock()
        empty_option = MagicMock()
        empty_option.count.return_value = 0
        popup_menu.locator.return_value = empty_option

        def page_locator(selector: str):
            if selector == 'div[style*="z-index: 99999"]':
                wrapper = MagicMock()
                wrapper.last = popup_menu
                return wrapper
            return empty_option

        page.locator.side_effect = page_locator

        with self.assertRaisesRegex(AssertionError, "Continue"):
            delete_module._click_delete_option(page, "YAS_NIFTY_mly_Ft_194307")

    def test_opens_collapsed_sidebar_before_clicking_dashboard(self):
        page = MagicMock()
        page.url = "https://soptools.tradestreet.in/#/user/newscript/scalping"
        dashboard_link = MagicMock()
        dashboard_link.count.return_value = 1
        dashboard_link.is_visible.return_value = False
        menu_button = MagicMock()
        menu_button.count.return_value = 1
        menu_button.is_visible.return_value = True

        page.locator.return_value = dashboard_link
        page.get_by_role.return_value = menu_button

        with patch.object(navigation_module, "expect"):
            delete_module._click_dashboard_menu(page)

        menu_button.click.assert_called_once()
        dashboard_link.click.assert_called_once()

    def test_rejects_empty_unique_name(self):
        with self.assertRaisesRegex(ValueError, "unique_name is required"):
            delete_module.delete_script(MagicMock(), "   ")

    def test_fails_if_confirm_button_is_not_yes(self):
        page = MagicMock()
        confirmation = MagicMock()
        confirmation.inner_text.return_value = "Are you sure?"
        confirm_button = MagicMock()
        confirm_button.inner_text.return_value = "Delete All"
        confirmation.locator.return_value = confirm_button
        page.locator.return_value = confirmation

        with self.assertRaisesRegex(AssertionError, "Yes"):
            delete_module._confirm_delete_popup(page)

        confirm_button.click.assert_not_called()

    def test_switches_continue_row_to_discontinue_before_deleting(self):
        target_name = "YAS_NIFTY_mly_Ft_194307"
        continue_row, _ = _make_row(
            ["1", "Continue", "NIFTY", "-", "Monthly", "Strike", "Fixed Target", target_name, "Mock Trade", ""]
        )
        discontinue_row, menu_button = _make_row(
            ["1", "Discontinue", "NIFTY", "-", "Monthly", "Strike", "Fixed Target", target_name, "Mock Trade", ""]
        )
        page = MagicMock()

        with (
            patch.object(delete_module, "navigate_to_current_scripts"),
            patch.object(delete_module, "_find_script_row", side_effect=[continue_row, discontinue_row]),
            patch.object(delete_module, "_dashboard_action_table", return_value=(MagicMock(), 7, 8, 9)),
            patch.object(delete_module, "_confirm_action") as mock_confirm_action,
            patch.object(delete_module, "_click_delete_option") as mock_click_delete,
            patch.object(delete_module, "_confirm_delete_popup") as mock_confirm_delete,
            patch.object(delete_module, "_assert_script_deleted") as mock_assert_deleted,
            patch.object(delete_module, "IMAGES_DIR") as mock_images_dir,
        ):
            mock_images_dir.__truediv__.return_value = "after_script_delete.png"
            delete_module.delete_script(page, target_name)

        continue_row.get_by_role("button", name=delete_module.CONTINUE_BUTTON_PATTERN).click.assert_called_once()
        mock_confirm_action.assert_called_once_with(page)
        menu_button.click.assert_called_once()
        mock_click_delete.assert_called_once_with(page, target_name)
        mock_confirm_delete.assert_called_once_with(page)
        mock_assert_deleted.assert_called_once_with(page, target_name, delete_module.STRATEGY_TAB)

    def test_refuses_to_click_continue_on_non_mock_trade_even_when_verify_false(self):
        target_name = "LIVE_NIFTY_mly_Ft_999999"
        continue_row, _ = _make_row(
            ["1", "Continue", "NIFTY", "-", "Monthly", "Strike", "Fixed Target", target_name, "Live Trade", ""]
        )
        page = MagicMock()

        with (
            patch.object(delete_module, "navigate_to_current_scripts"),
            patch.object(delete_module, "_find_script_row", return_value=continue_row),
            patch.object(delete_module, "_dashboard_action_table", return_value=(MagicMock(), 7, 8, 9)),
            patch.object(delete_module, "_confirm_action") as mock_confirm_action,
            patch.object(delete_module, "IMAGES_DIR"),
        ):
            with self.assertRaisesRegex(AssertionError, "not 'Mock Trade'"):
                delete_module.delete_script(page, target_name, verify_mock_trade=False)

        continue_row.get_by_role("button", name=delete_module.CONTINUE_BUTTON_PATTERN).click.assert_not_called()
        mock_confirm_action.assert_not_called()

    def test_no_switch_option_skips_clicking_continue(self):
        target_name = "YAS_NIFTY_mly_Ft_194307"
        continue_row, menu_button = _make_row(
            ["1", "Continue", "NIFTY", "-", "Monthly", "Strike", "Fixed Target", target_name, "Mock Trade", ""]
        )
        page = MagicMock()

        with (
            patch.object(delete_module, "navigate_to_current_scripts"),
            patch.object(delete_module, "_find_script_row", return_value=continue_row),
            patch.object(delete_module, "_dashboard_action_table", return_value=(MagicMock(), 7, 8, 9)),
            patch.object(delete_module, "_click_delete_option", side_effect=AssertionError("Continue state")),
            patch.object(delete_module, "IMAGES_DIR"),
        ):
            with self.assertRaisesRegex(AssertionError, "Continue state"):
                delete_module.delete_script(page, target_name, switch_to_discontinue=False)

        continue_row.get_by_role("button", name=delete_module.CONTINUE_BUTTON_PATTERN).click.assert_not_called()
        menu_button.click.assert_called_once()

    def test_handles_auto_dismissing_deleted_successfully_popup(self):
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

        page = MagicMock()
        confirmation = MagicMock()
        confirmation.inner_text.return_value = "Are you sure?\nYou won't be able to revert this!"
        confirm_button = MagicMock()
        confirm_button.inner_text.return_value = "Yes"
        confirmation.locator.return_value = confirm_button

        success_dialog = MagicMock()
        success_dialog.inner_text.return_value = "Deleted Successfully!\nThis Script will be Deleted"
        ok_button = MagicMock()
        ok_button.count.return_value = 1
        ok_button.is_visible.return_value = True
        ok_button.click.side_effect = PlaywrightTimeoutError("auto-closed")
        success_dialog.get_by_role.return_value = MagicMock(first=ok_button)

        result_locator = MagicMock()
        result_locator.count.return_value = 1
        result_locator.first = success_dialog

        def page_locator(selector: str):
            if selector == ".swal2-popup:visible":
                if confirm_button.click.called:
                    return result_locator
                return confirmation
            return MagicMock()

        page.locator.side_effect = page_locator

        delete_module._confirm_delete_popup(page)

        confirm_button.click.assert_called_once()
        ok_button.click.assert_called_once_with(timeout=2000)

    def test_post_action_wait_timer_applies_only_at_or_after_3pm_ist(self):
        from datetime import datetime
        import settings

        before_3pm = datetime(2026, 12, 29, 14, 59, 59, tzinfo=settings.IST)
        at_3pm = datetime(2026, 12, 29, 15, 0, 0, tzinfo=settings.IST)
        after_3pm = datetime(2026, 12, 29, 17, 47, 0, tzinfo=settings.IST)

        self.assertEqual(settings.post_action_wait_seconds(before_3pm), 0)
        self.assertEqual(settings.post_action_wait_seconds(at_3pm), 30)
        self.assertEqual(settings.post_action_wait_seconds(after_3pm), 30)

        page = MagicMock()
        with patch.object(settings, "post_action_wait_seconds", return_value=30):
            waited = settings.wait_after_script_action(page, "delete")
        self.assertEqual(waited, 30)
        page.wait_for_timeout.assert_called_once_with(30000)

        page_morning = MagicMock()
        with patch.object(settings, "post_action_wait_seconds", return_value=0):
            waited = settings.wait_after_script_action(page_morning, "delete")
        self.assertEqual(waited, 0)
        page_morning.wait_for_timeout.assert_not_called()

    def test_fails_if_script_still_present_after_delete(self):
        target_name = "YAS_NIFTY_mly_Ft_123456"
        row, _ = _make_row(
            ["1", "Discontinue", "NIFTY", "-", "Monthly", "Strike", "Fixed Target", target_name, "Mock Trade", ""]
        )
        table = _make_table(HEADERS, [row])
        page = MagicMock()

        with (
            patch.object(delete_module, "navigate_to_current_scripts"),
            patch.object(delete_module, "_dashboard_action_table", return_value=(table, 7, 8, 9)),
        ):
            with self.assertRaisesRegex(AssertionError, "still present"):
                delete_module._assert_script_deleted(page, target_name)

        self.assertEqual(page.reload.call_count, 3)
        page.reload.assert_any_call(wait_until="networkidle")


if __name__ == "__main__":
    unittest.main()
