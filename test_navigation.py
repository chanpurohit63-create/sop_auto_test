import unittest
from unittest.mock import MagicMock, patch

import navigation
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError


class NavigationTests(unittest.TestCase):
    def test_click_dashboard_menu_scopes_to_nav_link(self):
        page = MagicMock()
        page.url = "https://soptools.tradestreet.in/#/user/newscript/scalping/123"
        nav_link = MagicMock()
        nav_link.is_visible.return_value = True
        page.locator.return_value = nav_link

        with patch.object(navigation, "expect"):
            navigation._click_dashboard_menu(page)

        page.locator.assert_called_once_with('nav a[href="#/user/dashboard"]')
        nav_link.click.assert_called_once_with()

    def test_selects_configured_strategy_using_tab_role(self):
        page = MagicMock()
        strategy_tab = MagicMock()
        strategy_tab.count.return_value = 1
        strategy_tab.is_visible.return_value = True
        strategy_tab.get_attribute.return_value = "false"
        page.get_by_role.return_value = strategy_tab

        with patch.object(navigation, "expect"):
            navigation._select_strategy_tab(page, "Scalping Bot")

        page.get_by_role.assert_any_call(
            "tab",
            name="Scalping Bot",
            exact=True,
        )
        strategy_tab.click.assert_called_once_with()

    def test_rejects_unknown_strategy_before_dom_lookup(self):
        page = MagicMock()

        with self.assertRaisesRegex(ValueError, "Unsupported strategy tab"):
            navigation._select_strategy_tab(page, "Unknown Bot")

        page.get_by_role.assert_not_called()

    def test_opens_and_validates_scalping_form(self):
        page = MagicMock()
        page.url = "https://soptools.tradestreet.in/#/user/newscript/scalping"
        add_button = MagicMock()
        add_button.count.return_value = 1
        add_button.is_visible.return_value = True
        heading = MagicMock()
        heading.count.return_value = 1
        heading.is_visible.return_value = True
        heading.inner_text.return_value = "Add Script - Scalping"
        page.get_by_role.side_effect = [add_button, heading]

        with (
            patch.object(navigation, "navigate_to_current_scripts"),
            patch.object(navigation, "expect"),
            patch.object(navigation, "IMAGES_DIR") as images_dir,
        ):
            navigation.open_add_script_form(page, "Scalping Bot")

        add_button.click.assert_called_once_with(timeout=3000)
        images_dir.mkdir.assert_not_called()

    def test_retries_add_script_when_live_layout_never_stabilizes(self):
        page = MagicMock()
        page.url = "https://soptools.tradestreet.in/#/user/newscript/scalping"
        add_button = MagicMock()
        add_button.count.return_value = 1
        add_button.is_visible.return_value = True
        add_button.is_enabled.return_value = True
        add_button.evaluate.return_value = True
        add_button.click.side_effect = [
            PlaywrightTimeoutError("waiting for element to be stable"),
            None,
        ]
        heading = MagicMock()
        heading.count.return_value = 1
        heading.is_visible.return_value = True
        heading.inner_text.return_value = "Add Script - Scalping"
        page.get_by_role.side_effect = [add_button, heading]

        with (
            patch.object(navigation, "navigate_to_current_scripts"),
            patch.object(navigation, "expect"),
            patch.object(navigation, "IMAGES_DIR"),
        ):
            navigation.open_add_script_form(page, "Scalping Bot")

        self.assertEqual(add_button.evaluate.call_count, 2)
        self.assertIn("scrollIntoView", add_button.evaluate.call_args_list[0].args[0])
        self.assertIn("elementFromPoint", add_button.evaluate.call_args_list[1].args[0])
        self.assertEqual(add_button.click.call_count, 2)
        self.assertEqual(
            add_button.click.call_args_list[0].kwargs,
            {"timeout": 3000},
        )
        self.assertEqual(
            add_button.click.call_args_list[1].kwargs,
            {"force": True, "timeout": 5000},
        )

    def test_charting_platform_missing_add_script_fails_with_diagnostics(self):
        page = MagicMock()
        page.url = "https://soptools.tradestreet.in/#/user/dashboard"
        add_button = MagicMock()
        add_button.count.return_value = 0
        page.get_by_role.return_value = add_button

        with (
            patch.object(navigation, "navigate_to_current_scripts"),
            patch.object(navigation, "IMAGES_DIR") as images_dir,
        ):
            with self.assertRaisesRegex(AssertionError, "Add Script button"):
                navigation.open_add_script_form(page, "ChartingPlatform Bot")

        page.screenshot.assert_called_once()
        images_dir.mkdir.assert_called_once_with(parents=True, exist_ok=True)


if __name__ == "__main__":
    unittest.main()
