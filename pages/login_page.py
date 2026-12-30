"""Login page object wrapping the existing login.py module."""

from __future__ import annotations

import login as login_module


class LoginPage:
    def __init__(self, page) -> None:
        self.page = page

    def sign_in(self, timeout_seconds: int = 120) -> None:
        """Authenticate using env vars or interactive prompt via existing login.py."""
        login_module.login(self.page, timeout_seconds=timeout_seconds)
