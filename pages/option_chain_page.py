"""Option Chain page object (read-only navigation and inspection hooks).

Live contract-table selectors depend on account/market data being loaded and
are intentionally gated until Phase 5 live verification.
"""

from __future__ import annotations

import re

from playwright.sync_api import expect


OPTION_CHAIN_URL = re.compile(r".*/#/user/OptionChain/?(?:\?.*)?$", re.I)


class OptionChainPage:
    def __init__(self, page) -> None:
        self.page = page

    def open(self) -> None:
        link = self.page.locator('nav a[href="#/user/OptionChain"]')
        if link.count() > 0 and link.first.is_visible():
            link.first.click()
        else:
            self.page.get_by_role("link", name=re.compile(r"Option Chain", re.I)).first.click()
        expect(self.page).to_have_url(OPTION_CHAIN_URL, timeout=15000)
        self.page.wait_for_load_state("networkidle")

    def combobox_count(self) -> int:
        return self.page.get_by_role("combobox").count()

    def is_loading_contracts(self) -> bool:
        return self.page.get_by_text(
            re.compile(r"Loading contract details", re.I)
        ).count() > 0

    def has_option_action_buttons(self) -> dict[str, int]:
        return {
            "buy_buttons": self.page.get_by_role("button", name=re.compile(r"\bBUY\b", re.I)).count(),
            "sell_buttons": self.page.get_by_role("button", name=re.compile(r"\bSELL\b", re.I)).count(),
        }
