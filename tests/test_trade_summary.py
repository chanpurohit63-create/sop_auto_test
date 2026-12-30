"""Aggregate Trade Summary validation tests against the 10-trade baseline."""

from decimal import Decimal

import pytest

from utils.assertions import assert_validation_passed
from utils.history_parser import parse_dicts
from utils.test_data import EXPECTED_HISTORICAL_SUMMARY, HISTORICAL_10_TRADES
from utils.trade_validator import compute_trade_summary, validate_trade_summary


pytestmark = pytest.mark.offline


def test_historical_10_trade_summary_matches_expected_totals(qa_meta):
    """Verify total=10, executed=7, cancelled=3, wins=3, losses=4, profit=289.50, loss=364.50, net=-75.00."""
    records = parse_dicts(HISTORICAL_10_TRADES)
    result = validate_trade_summary(records, EXPECTED_HISTORICAL_SUMMARY)
    assert_validation_passed(result, "Historical 10-trade summary")
    qa_meta(
        test_case_id="SUM-HIST-10",
        actual_result=result.summary,
    )


def test_summary_detects_mismatched_net_pnl():
    """Ensure validate_trade_summary reports exact Decimal mismatches."""
    records = parse_dicts(HISTORICAL_10_TRADES)
    bad_expected = dict(EXPECTED_HISTORICAL_SUMMARY, net_pnl=Decimal("0.00"))
    result = validate_trade_summary(records, bad_expected)
    assert result.passed is False
    assert "net_pnl" in result.mismatches


def test_summary_gross_profit_minus_gross_loss_equals_net_pnl():
    """Confirm accounting invariant: Gross Profit - Gross Loss == Net PnL."""
    summary = compute_trade_summary(parse_dicts(HISTORICAL_10_TRADES))
    assert summary.gross_profit - summary.gross_loss == summary.net_pnl
