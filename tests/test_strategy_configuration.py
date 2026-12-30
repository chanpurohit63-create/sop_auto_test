"""Strategy configuration validation tests (including Dual_Breakout_Strategy baseline)."""

import pytest

from utils.assertions import assert_validation_passed
from utils.test_data import DUAL_BREAKOUT_STRATEGY_CONFIG
from utils.trade_validator import EXPECTED_STRATEGY_FIELDS, validate_strategy_config


def test_expected_strategy_field_catalog_covers_all_30_fields():
    """Confirm all 30 requested strategy configuration fields are registered."""
    assert len(EXPECTED_STRATEGY_FIELDS) == 30
    assert "Strategy Tag (STG)" in EXPECTED_STRATEGY_FIELDS
    assert "Plan Name" in EXPECTED_STRATEGY_FIELDS
    assert "Depth of Strike" in EXPECTED_STRATEGY_FIELDS


def test_dual_breakout_strategy_config_matches_ui_aliases_and_decimals(qa_meta):
    """Validate Dual_Breakout_Strategy saved config matches UI display with aliases."""
    actual_ui = {
        "Strategy": "Dual_Breakout_Strategy",
        "group": "BANKNIFTY23NOV26F",
        "MainSymbol": "BANKNIFTY",
        "Exchange": "NFO",
        "tradeexecution": "Mock Trade",
        "instrumenttype": "FUTIDX",
        "ttype": "BUY",
        "tstype": "Point",
        "bookingvalue": "1.0",
        "Stoploss": "1.00",
        "tradecount": "10",
        "entrytime": "09:15:00",
        "exittime": "15:14:00",
        "workingday": ["Saturday", "Friday", "Thursday", "Wednesday", "Tuesday", "Monday"],
    }
    aliases = {
        "Strategy Tag (STG)": "group",
        "Main Symbol": "MainSymbol",
        "Trade Execution": "tradeexecution",
        "Instrument Type": "instrumenttype",
        "Trade Type": "ttype",
        "Target Type": "tstype",
        "Target": "bookingvalue",
        "Trades Per Day": "tradecount",
        "Entry Time": "entrytime",
        "Exit Time": "exittime",
        "Working Day": "workingday",
    }
    result = validate_strategy_config(
        DUAL_BREAKOUT_STRATEGY_CONFIG,
        actual_ui,
        field_aliases=aliases,
    )
    assert_validation_passed(result, "Dual_Breakout_Strategy config")
    qa_meta(test_case_id="CFG-DUAL-BREAKOUT", actual_result=result.summary)


def test_strategy_config_reports_mismatches_and_missing_fields():
    """Ensure silent reverts (like Exit Day) and missing fields fail clearly."""
    result = validate_strategy_config(
        {"Exit Day": "Delivery", "Lot": "2", "Plan Name": "Demo"},
        {"Exit Day": "Intraday", "Lot": "2"},
    )
    assert result.passed is False
    assert result.mismatches == {"Exit Day": ("Delivery", "Intraday")}
    assert result.missing_fields == ["Plan Name"]


@pytest.mark.live
def test_live_strategy_configuration_roundtrip():
    """Live Mock Trade strategy config validation (disabled until approved)."""
    pytest.fail("Live test placeholder; implement in Phase 5 after approval.")
