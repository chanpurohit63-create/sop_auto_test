"""Strategy page object wrapping add_script.py and edit_script.py."""

from __future__ import annotations

from decimal import Decimal

import add_script as add_module
import edit_script as edit_module
from settings import STRATEGY_TAB


class StrategyPage:
    def __init__(self, page) -> None:
        self.page = page

    def add_mock_script(
        self,
        trade_side: str,
        target_offset: Decimal,
        strategy_name: str = STRATEGY_TAB,
    ) -> str:
        return add_module.add_script(
            self.page, trade_side, target_offset, strategy_name=strategy_name
        )

    def edit_mock_script(
        self,
        unique_name: str,
        updates: dict[str, object],
        strategy_name: str = STRATEGY_TAB,
        *,
        verify_mock_trade: bool = True,
        switch_to_discontinue: bool = True,
        verify_persistence: bool = True,
        strict_verify: bool = False,
        continue_after_edit: bool = True,
    ) -> edit_module.EditResult:
        return edit_module.edit_script(
            self.page,
            unique_name,
            updates,
            strategy_name=strategy_name,
            verify_mock_trade=verify_mock_trade,
            switch_to_discontinue=switch_to_discontinue,
            verify_persistence=verify_persistence,
            strict_verify=strict_verify,
            continue_after_edit=continue_after_edit,
        )
