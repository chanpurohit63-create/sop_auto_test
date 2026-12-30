"""Dashboard page object wrapping navigation, continue, and delete modules."""

from __future__ import annotations

import continue_script as continue_module
import delete_script as delete_module
import navigation as navigation_module
from settings import STRATEGY_TAB


class DashboardPage:
    def __init__(self, page) -> None:
        self.page = page

    def go_to_current_scripts(self, strategy_name: str = STRATEGY_TAB) -> None:
        navigation_module.navigate_to_current_scripts(self.page, strategy_name)

    def open_add_script(self, strategy_name: str = STRATEGY_TAB) -> None:
        navigation_module.open_add_script_form(self.page, strategy_name)

    def find_script_row(self, unique_name: str):
        return continue_module._find_script_row(self.page, unique_name)

    def continue_mock_script(
        self,
        unique_name: str,
        wait_seconds: int = 0,
        strategy_name: str = STRATEGY_TAB,
    ) -> None:
        continue_module.continue_script(
            self.page, unique_name, wait_seconds, strategy_name=strategy_name
        )

    def delete_mock_script(
        self,
        unique_name: str,
        strategy_name: str = STRATEGY_TAB,
        *,
        verify_mock_trade: bool = True,
        switch_to_discontinue: bool = True,
    ) -> None:
        delete_module.delete_script(
            self.page,
            unique_name,
            strategy_name=strategy_name,
            verify_mock_trade=verify_mock_trade,
            switch_to_discontinue=switch_to_discontinue,
        )
