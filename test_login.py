import io
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

import login as login_module


class LoginTests(unittest.TestCase):
    def setUp(self):
        self.page = MagicMock()
        self.captcha_elements = MagicMock()
        self.page.locator.return_value = self.captcha_elements
        self.expectation = MagicMock()
        self.expectation.to_have_url.return_value = None
        self.expectation_factory = patch.object(
            login_module,
            "expect",
            return_value=self.expectation,
        )
        self.expect = self.expectation_factory.start()
        self.addCleanup(self.expectation_factory.stop)

        self.environment = patch.dict(
            os.environ,
            {
                "SOPTOOLS_USERNAME": "test-user",
                "SOPTOOLS_PASSWORD": "test-password",
            },
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_captcha_present_waits_for_manual_completion(self):
        self.captcha_elements.count.return_value = 1
        self.captcha_elements.nth.return_value.is_visible.return_value = True
        output = io.StringIO()

        with redirect_stdout(output):
            login_module.login(self.page)

        self.page.get_by_role.assert_not_called()
        self.expectation.to_have_url.assert_called_once_with(
            login_module.LOGIN_SUCCESS_URL,
            timeout=120000,
        )
        self.assertIn("visible browser", output.getvalue())
        self.assertNotIn("test-password", output.getvalue())

    def test_captcha_absent_preserves_automatic_sign_in(self):
        self.captcha_elements.count.return_value = 0

        login_module.login(self.page, timeout_seconds=45)

        self.page.get_by_role.assert_called_once_with("button", name="Sign In")
        self.page.get_by_role.return_value.click.assert_called_once_with()
        self.expectation.to_have_url.assert_called_once_with(
            login_module.LOGIN_SUCCESS_URL,
            timeout=45000,
        )

    def test_strips_username_whitespace_before_filling(self):
        self.captcha_elements.count.return_value = 0
        with patch.dict(os.environ, {"SOPTOOLS_USERNAME": "  test-user  "}):
            login_module.login(self.page)

        self.page.fill.assert_any_call('input[name="username"]', "test-user")

    def test_login_timeout_raises_safe_timeout_message(self):
        self.captcha_elements.count.return_value = 0
        self.expectation.to_have_url.side_effect = PlaywrightTimeoutError(
            "page details are intentionally omitted"
        )

        with self.assertRaisesRegex(TimeoutError, "120 seconds"):
            login_module.login(self.page)


if __name__ == "__main__":
    unittest.main()
