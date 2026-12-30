"""Option Chain contract mapping and premium-delta tests."""

import pytest

from utils.test_data import OPTION_CHAIN_NIFTY_EXAMPLE
from utils.trade_validator import (
    build_expected_option_symbol,
    parse_option_symbol,
    validate_option_chain_mapping,
)


def test_nifty_option_chain_mapping_and_informational_premium_delta(qa_meta):
    """Verify NIFTY 2026-11-17 24900 CE maps to NIFTY17NOV26C24900 without auto-failing on premium diff."""
    ex = OPTION_CHAIN_NIFTY_EXAMPLE
    result = validate_option_chain_mapping(
        symbol=str(ex["symbol"]),
        expiry_iso=str(ex["expiry_iso"]),
        strike_price=ex["strike_price"],
        option_type=str(ex["option_type"]),
        actual_contract_symbol=str(ex["historical_contract_symbol"]),
        option_chain_premium=ex["option_chain_premium"],
        executed_entry_price=ex["historical_entry_price"],
    )
    assert result.passed is True
    assert result.details["premium_difference"] == "-5.15"
    assert len(result.warnings) == 1
    assert "not automatically flagged as a bug" in result.warnings[0].casefold()
    qa_meta(test_case_id="OPT-MAP-NIFTY", actual_result=result.summary)


def test_detects_mismatched_strike_or_option_type():
    """Fail mapping when CE vs PE or strike price differs."""
    assert build_expected_option_symbol("NIFTY", "2026-11-17", "24900", "PE") == "NIFTY17NOV26P24900"
    parsed = parse_option_symbol("NIFTY17NOV26C24900")
    assert parsed == {
        "root": "NIFTY",
        "expiry_token": "17NOV26",
        "option_type": "CE",
        "strike": "24900",
    }
    bad = validate_option_chain_mapping(
        symbol="NIFTY",
        expiry_iso="2026-11-17",
        strike_price="24900",
        option_type="CE",
        actual_contract_symbol="NIFTY17NOV26P25000",
    )
    assert bad.passed is False
    assert "contract_symbol" in bad.mismatches


@pytest.mark.live
def test_live_option_chain_inspection():
    """Live Option Chain selector and contract inspection (disabled until approved)."""
    pytest.fail("Live test placeholder; implement in Phase 5 after approval.")
