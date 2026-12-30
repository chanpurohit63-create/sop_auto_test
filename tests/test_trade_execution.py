"""SL/Target execution slippage diagnostic tests (informational, not blind bugs)."""

from decimal import Decimal

import pytest

from utils.history_parser import parse_dicts
from utils.test_data import HISTORICAL_10_TRADES
from utils.trade_validator import build_execution_diagnostic


pytestmark = pytest.mark.offline


def test_historical_sl_and_target_slippage_diagnostics(qa_meta):
    """Report price differences on all 7 executed trades without auto-failing as bugs."""
    records = [r for r in parse_dicts(HISTORICAL_10_TRADES) if not r.is_cancelled]
    diagnostics = {r.s_no: build_execution_diagnostic(r) for r in records}

    # Historical SL exits (all executed below configured SL for BUY -> adverse slippage).
    assert diagnostics["2"].price_difference == Decimal("-3.45")
    assert diagnostics["2"].classification == "ADVERSE_SLIPPAGE"
    assert diagnostics["4"].price_difference == Decimal("-2.10")
    assert diagnostics["5"].price_difference == Decimal("-0.40")
    assert diagnostics["8"].price_difference == Decimal("-2.20")

    # Historical Target exits (all executed above configured Target for BUY -> favorable slippage).
    assert diagnostics["1"].price_difference == Decimal("2")
    assert diagnostics["1"].classification == "FAVORABLE_SLIPPAGE"
    assert diagnostics["3"].price_difference == Decimal("2.70")
    assert diagnostics["6"].price_difference == Decimal("1.95")

    qa_meta(
        test_case_id="EXEC-SLIP-HIST",
        actual_result=(
            "Target exits favorable (+2, +2.70, +1.95); "
            "SL exits adverse (-3.45, -2.10, -0.40, -2.20); "
            "flagged for tick/delay investigation, not auto-bug."
        ),
    )


def test_exact_match_and_sell_slippage_direction():
    """Verify EXACT_MATCH and SELL-side slippage classification."""
    from utils.trade_calculator import analyze_execution_slippage

    exact = analyze_execution_slippage("100", "100", "BUY", "Target")
    assert exact.classification == "EXACT_MATCH"

    sell_fav = analyze_execution_slippage("100", "98.5", "SELL", "Target", trigger_price="99.9", execution_delay_seconds="0.4")
    assert sell_fav.classification == "FAVORABLE_SLIPPAGE"
    assert sell_fav.trigger_price == Decimal("99.9")
    assert sell_fav.execution_delay_seconds == Decimal("0.4")

    sell_adv = analyze_execution_slippage("100", "102.0", "SELL", "SL")
    assert sell_adv.classification == "ADVERSE_SLIPPAGE"
