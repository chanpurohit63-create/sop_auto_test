import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch

import add_script as add_script_module


class AddScriptTests(unittest.TestCase):
    def test_scalping_form_uses_current_selectors_and_mock_trade(self):
        page = MagicMock()
        expiry_control = MagicMock()
        expiry_controls = MagicMock()
        expiry_controls.count.return_value = 4
        expiry_controls.nth.return_value = expiry_control

        monthly_option = MagicMock()
        monthly_option.count.return_value = 1
        monthly_option.is_visible.return_value = True

        unique_name_input = MagicMock()
        unique_name_input.count.return_value = 1
        unique_name_input.is_visible.return_value = True
        unique_name_input.input_value.return_value = "AUTO_NIFTY_mly_Ft_123456"

        fields = {}
        for selector in (
            "#ttype",
            "#tstype",
            "#targetselection",
            "#bookingvalue",
            "#tradeexecution",
        ):
            field = MagicMock()
            field.count.return_value = 1
            field.is_visible.return_value = True
            field.is_enabled.return_value = True
            fields[selector] = field

        fields["#ttype"].input_value.return_value = "BUY"
        fields["#tstype"].input_value.return_value = "Point"
        fields["#targetselection"].input_value.return_value = "Fixed Target"
        fields["#bookingvalue"].input_value.return_value = "10"
        fields["#tradeexecution"].input_value.return_value = "Mock Trade"

        page.locator.side_effect = lambda selector: (
            expiry_controls
            if selector == ".react-select__control"
            else fields[selector]
        )
        page.get_by_role.side_effect = lambda role, **kwargs: (
            monthly_option
            if role == "option"
            else unique_name_input
        )

        with patch.object(add_script_module, "expect"):
            unique_name = add_script_module._set_scalping_form(
                page,
                "BUY",
                Decimal("10"),
            )

        self.assertEqual(unique_name, "AUTO_NIFTY_mly_Ft_123456")
        fields["#ttype"].select_option.assert_called_once_with("BUY")
        fields["#tstype"].select_option.assert_called_once_with("Point")
        fields["#targetselection"].select_option.assert_called_once_with(
            "Fixed Target"
        )
        fields["#bookingvalue"].fill.assert_called_once_with("10")
        fields["#tradeexecution"].select_option.assert_called_once_with(
            label="Mock Trade"
        )

    def test_dismiss_result_dialog_handles_auto_detached_popup(self):
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

        page = MagicMock()
        dialog = MagicMock()
        dialog.count.return_value = 1
        dialog.inner_text.return_value = "Script Added !\nScript has been added successfully"
        ok_button = MagicMock()
        ok_button.count.return_value = 1
        ok_button.first.click.side_effect = PlaywrightTimeoutError("element detached")
        dialog.get_by_role.return_value = ok_button
        page.locator.return_value = dialog

        add_script_module._dismiss_result_dialog(page)

        ok_button.first.click.assert_called_once_with(timeout=2000)

    def test_non_scalping_forms_are_not_submitted_without_field_mapping(self):
        page = MagicMock()
        page.url = "https://soptools.tradestreet.in/#/user/newscript/option"

        with (
            patch.object(add_script_module, "open_add_script_form"),
            patch.object(add_script_module, "IMAGES_DIR"),
        ):
            with self.assertRaisesRegex(NotImplementedError, "No script was created"):
                add_script_module.add_script(
                    page,
                    "BUY",
                    Decimal("10"),
                    "Option Strategy Bot",
                )

        page.get_by_role.assert_not_called()
        page.screenshot.assert_called_once()


if __name__ == "__main__":
    unittest.main()
