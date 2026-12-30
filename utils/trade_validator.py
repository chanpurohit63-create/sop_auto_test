"""Data-driven validators for strategy config, option chain, SL/Target, PnL, cancellations, and summary."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from utils.history_parser import TradeRecord
from utils.trade_calculator import (
    ZERO,
    SlippageDiagnostic,
    analyze_execution_slippage,
    calculate_pnl,
    calculate_target_and_stoploss,
    quantize_money,
    resolve_executed_quantity,
    to_decimal,
)


ALLOWED_CANCEL_REASON_KEYWORDS = (
    "timeframe expired",
    "paper discontinue",
    "trading disabled",
    "script discontinued",
    "invalid signal",
    "entry not executed",
    "duplicate signal",
    "cancelled",
    "canceled",
)

EXPECTED_STRATEGY_FIELDS = (
    "Trading",
    "Symbol",
    "Strategy Tag (STG)",
    "Exchange",
    "Lot",
    "Target",
    "Stoploss",
    "Strategy Type",
    "Trade Execution",
    "Product Type",
    "Entry Time",
    "Exit Time",
    "Lower Range",
    "Higher Range",
    "Instrument Name",
    "Expiry Type",
    "Spread",
    "Depth of Strike",
    "Strike Type",
    "Instrument Type",
    "Trade Type",
    "Group Name",
    "Main Symbol",
    "Trades Per Day",
    "Profit",
    "Loss",
    "Working Day",
    "Task Time",
    "Expiry Date",
    "Plan Name",
)

_OPTION_SYMBOL_RE = re.compile(
    r"^(?P<root>[A-Z]+)(?P<day>\d{2})(?P<month>[A-Z]{3})(?P<year>\d{2})(?P<opt>[CP])(?P<strike>\d+(?:\.\d+)?)$"
)


@dataclass
class ValidationResult:
    """Structured result for any QA validator."""

    passed: bool
    summary: str
    mismatches: dict[str, tuple[Any, Any]] = field(default_factory=dict)
    missing_fields: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TradeSummary:
    """Computed aggregate metrics across a set of Trade History records."""

    total_trades: int
    executed_trades: int
    cancelled_trades: int
    winning_trades: int
    losing_trades: int
    breakeven_trades: int
    gross_profit: Decimal
    gross_loss: Decimal
    net_pnl: Decimal


def _normalize_config_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(name).casefold())


def _values_match(expected: Any, actual: Any) -> bool:
    if isinstance(expected, (list, tuple, set)) and isinstance(actual, (list, tuple, set)):
        return {str(v).strip().casefold() for v in expected} == {
            str(v).strip().casefold() for v in actual
        }
    exp_str = str(expected).strip()
    act_str = str(actual).strip()
    if exp_str.casefold() == act_str.casefold():
        return True
    try:
        return to_decimal(exp_str) == to_decimal(act_str)
    except ValueError:
        return False


def validate_strategy_config(
    expected: dict[str, Any],
    actual: dict[str, Any],
    *,
    field_aliases: dict[str, str] | None = None,
) -> ValidationResult:
    """Compare expected strategy configuration against values displayed/stored in UI."""
    normalized_actual = {_normalize_config_key(k): (k, v) for k, v in actual.items()}
    alias_map = (
        {_normalize_config_key(k): _normalize_config_key(v) for k, v in field_aliases.items()}
        if field_aliases
        else {}
    )

    mismatches: dict[str, tuple[Any, Any]] = {}
    missing: list[str] = []
    matched: list[str] = []

    for exp_key, exp_val in expected.items():
        norm_key = _normalize_config_key(exp_key)
        lookup_key = alias_map.get(norm_key, norm_key)
        if lookup_key not in normalized_actual:
            missing.append(exp_key)
            continue
        _, act_val = normalized_actual[lookup_key]
        if _values_match(exp_val, act_val):
            matched.append(exp_key)
        else:
            mismatches[exp_key] = (exp_val, act_val)

    passed = not mismatches and not missing
    summary = (
        f"Strategy config validation: {'PASS' if passed else 'FAIL'} "
        f"(matched={len(matched)}, mismatches={len(mismatches)}, missing={len(missing)})"
    )
    return ValidationResult(
        passed=passed,
        summary=summary,
        mismatches=mismatches,
        missing_fields=missing,
        details={"matched_fields": matched},
    )


def build_expected_option_symbol(
    symbol: str,
    expiry_iso: str,
    strike_price: object,
    option_type: str,
) -> str:
    """Format canonical option contract symbol (e.g., NIFTY17NOV26C24900)."""
    dt = datetime.strptime(expiry_iso.strip(), "%Y-%m-%d")
    opt_char = "C" if option_type.strip().upper() in {"CE", "CALL", "C"} else "P"
    strike_dec = to_decimal(strike_price, "strike_price")
    strike_str = str(int(strike_dec)) if strike_dec == int(strike_dec) else str(strike_dec)
    return f"{symbol.strip().upper()}{dt.strftime('%d%b%y').upper()}{opt_char}{strike_str}"


def parse_option_symbol(contract_symbol: str) -> dict[str, str] | None:
    match = _OPTION_SYMBOL_RE.fullmatch(contract_symbol.strip().upper())
    if not match:
        return None
    opt_code = match.group("opt")
    return {
        "root": match.group("root"),
        "expiry_token": f"{match.group('day')}{match.group('month')}{match.group('year')}",
        "option_type": "CE" if opt_code == "C" else "PE",
        "strike": match.group("strike"),
    }


def validate_option_chain_mapping(
    *,
    symbol: str,
    expiry_iso: str,
    strike_price: object,
    option_type: str,
    actual_contract_symbol: str,
    option_chain_premium: object | None = None,
    executed_entry_price: object | None = None,
) -> ValidationResult:
    """Validate Option Chain contract mapping and record premium delta as info."""
    expected_contract = build_expected_option_symbol(
        symbol, expiry_iso, strike_price, option_type
    )
    actual_norm = actual_contract_symbol.strip().upper()
    mismatches: dict[str, tuple[Any, Any]] = {}
    warnings: list[str] = []
    details: dict[str, Any] = {
        "expected_contract": expected_contract,
        "actual_contract": actual_norm,
        "parsed_actual": parse_option_symbol(actual_norm),
    }

    if actual_norm != expected_contract:
        mismatches["contract_symbol"] = (expected_contract, actual_norm)

    if option_chain_premium is not None and executed_entry_price is not None:
        chain_p = to_decimal(option_chain_premium, "option_chain_premium")
        entry_p = to_decimal(executed_entry_price, "executed_entry_price")
        delta = entry_p - chain_p
        details["option_chain_premium"] = str(chain_p)
        details["executed_entry_price"] = str(entry_p)
        details["premium_difference"] = str(delta)
        if delta != ZERO:
            warnings.append(
                f"Option Chain premium ({chain_p}) differs from executed Entry Price "
                f"({entry_p}) by {delta}. Not automatically flagged as a bug; compare "
                "against execution-time market data or mock execution rules."
            )

    passed = not mismatches
    return ValidationResult(
        passed=passed,
        summary=(
            f"Option Chain mapping: {'PASS' if passed else 'FAIL'} "
            f"(expected={expected_contract}, actual={actual_norm})"
        ),
        mismatches=mismatches,
        warnings=warnings,
        details=details,
    )


def validate_trade_target_sl(
    record: TradeRecord,
    target_value: object,
    sl_value: object,
    *,
    measurement_type: str = "Point",
    is_option: bool = True,
    tolerance: Decimal = Decimal("0"),
) -> ValidationResult:
    """Validate displayed Target and SL levels against Decimal calculations."""
    calc = calculate_target_and_stoploss(
        record.entry_price,
        target_value,
        sl_value,
        record.trade,
        measurement_type,
        is_option=is_option,
    )
    mismatches: dict[str, tuple[Any, Any]] = {}
    warnings: list[str] = []

    if calc.target.warning:
        warnings.append(calc.target.warning)
    if calc.stoploss.warning:
        warnings.append(calc.stoploss.warning)

    if record.target:
        actual_target = to_decimal(record.target, "target")
        if abs(actual_target - calc.target.calculated_price) > tolerance:
            mismatches["target"] = (calc.target.calculated_price, actual_target)
    if record.sl:
        actual_sl = to_decimal(record.sl, "sl")
        if abs(actual_sl - calc.stoploss.calculated_price) > tolerance:
            mismatches["sl"] = (calc.stoploss.calculated_price, actual_sl)

    passed = not mismatches
    return ValidationResult(
        passed=passed,
        summary=(
            f"Target/SL validation for {record.symbol}: {'PASS' if passed else 'FAIL'}"
        ),
        mismatches=mismatches,
        warnings=warnings,
        details={
            "expected_target": str(calc.target.calculated_price),
            "expected_sl": str(calc.stoploss.calculated_price),
            "target_valid_option_premium": calc.target.is_valid_option_premium,
            "sl_valid_option_premium": calc.stoploss.is_valid_option_premium,
        },
    )


def validate_trade_pnl(
    record: TradeRecord,
    *,
    lot_multiplier: object | None = None,
    tolerance: Decimal = Decimal("0.01"),
) -> ValidationResult:
    """Validate recorded PnL using exact Decimal math and resolved quantity."""
    if record.is_cancelled:
        return validate_cancelled_trade(record)

    qty_info = resolve_executed_quantity(
        record.as_dict(), lot_multiplier=lot_multiplier
    )
    if qty_info.quantity is None:
        return ValidationResult(
            passed=False,
            summary=f"PnL validation BLOCKED/MISSING quantity for {record.symbol}",
            missing_fields=["quantity"],
            warnings=[qty_info.note] if qty_info.note else [],
        )

    expected_pnl = quantize_money(
        calculate_pnl(
            record.entry_price,
            record.exit_price,
            qty_info.quantity,
            record.trade,
        )
    )
    actual_pnl = to_decimal(record.pnl, "pnl")
    mismatches: dict[str, tuple[Any, Any]] = {}
    if abs(actual_pnl - expected_pnl) > tolerance:
        mismatches["pnl"] = (expected_pnl, actual_pnl)

    passed = not mismatches
    return ValidationResult(
        passed=passed,
        summary=(
            f"PnL validation for {record.symbol}: {'PASS' if passed else 'FAIL'} "
            f"(expected={expected_pnl}, actual={actual_pnl}, qty={qty_info.quantity})"
        ),
        mismatches=mismatches,
        details={
            "expected_pnl": str(expected_pnl),
            "actual_pnl": str(actual_pnl),
            "quantity": str(qty_info.quantity),
            "quantity_source": qty_info.source,
        },
    )


def validate_cancelled_trade(
    record: TradeRecord,
    *,
    allowed_reason_keywords: tuple[str, ...] = ALLOWED_CANCEL_REASON_KEYWORDS,
) -> ValidationResult:
    """Ensure cancelled trades have no artificial entry/exit/PnL and a valid reason."""
    mismatches: dict[str, tuple[Any, Any]] = {}
    warnings: list[str] = []

    if not record.is_cancelled:
        mismatches["status"] = ("Cancelled", record.status or record.exit_reason)

    for label, raw in (
        ("entry_price", record.entry_price),
        ("exit_price", record.exit_price),
        ("pnl", record.pnl),
    ):
        if raw.strip() == "":
            warnings.append(f"Cancelled trade field {label!r} is blank.")
            continue
        numeric = to_decimal(raw, label)
        if numeric != ZERO:
            mismatches[label] = (ZERO, numeric)

    reason_text = record.exit_reason.strip()
    if not reason_text:
        mismatches["exit_reason"] = ("non-empty cancellation reason", "")
    elif not any(kw in reason_text.casefold() for kw in allowed_reason_keywords):
        warnings.append(f"Unrecognized cancellation reason: {reason_text!r}")

    passed = not mismatches
    return ValidationResult(
        passed=passed,
        summary=(
            f"Cancelled trade validation ({record.s_no or record.symbol}): "
            f"{'PASS' if passed else 'FAIL'}"
        ),
        mismatches=mismatches,
        warnings=warnings,
        details={"exit_reason": reason_text},
    )


def compute_trade_summary(records: list[TradeRecord]) -> TradeSummary:
    """Aggregate total, executed, cancelled, win/loss, gross profit/loss, and net PnL."""
    executed = [r for r in records if not r.is_cancelled]
    cancelled = [r for r in records if r.is_cancelled]

    winning = 0
    losing = 0
    breakeven = 0
    gross_profit = ZERO
    gross_loss = ZERO
    net_pnl = ZERO

    for record in executed:
        pnl = to_decimal(record.pnl, "pnl")
        net_pnl += pnl
        if pnl > ZERO:
            winning += 1
            gross_profit += pnl
        elif pnl < ZERO:
            losing += 1
            gross_loss += abs(pnl)
        else:
            breakeven += 1

    return TradeSummary(
        total_trades=len(records),
        executed_trades=len(executed),
        cancelled_trades=len(cancelled),
        winning_trades=winning,
        losing_trades=losing,
        breakeven_trades=breakeven,
        gross_profit=quantize_money(gross_profit),
        gross_loss=quantize_money(gross_loss),
        net_pnl=quantize_money(net_pnl),
    )


def validate_trade_summary(
    records: list[TradeRecord],
    expected: dict[str, Any],
    *,
    tolerance: Decimal = Decimal("0.01"),
) -> ValidationResult:
    """Compare computed trade summary against expected counts and Decimal totals."""
    actual = compute_trade_summary(records)
    actual_map: dict[str, Any] = {
        "total_trades": actual.total_trades,
        "executed_trades": actual.executed_trades,
        "cancelled_trades": actual.cancelled_trades,
        "winning_trades": actual.winning_trades,
        "losing_trades": actual.losing_trades,
        "breakeven_trades": actual.breakeven_trades,
        "gross_profit": actual.gross_profit,
        "gross_loss": actual.gross_loss,
        "net_pnl": actual.net_pnl,
    }
    mismatches: dict[str, tuple[Any, Any]] = {}
    for key, exp_val in expected.items():
        if key not in actual_map:
            continue
        act_val = actual_map[key]
        if isinstance(act_val, Decimal):
            exp_dec = to_decimal(exp_val, key)
            if abs(act_val - exp_dec) > tolerance:
                mismatches[key] = (exp_dec, act_val)
        elif int(exp_val) != int(act_val):
            mismatches[key] = (exp_val, act_val)

    passed = not mismatches
    return ValidationResult(
        passed=passed,
        summary=(
            f"Trade summary validation: {'PASS' if passed else 'FAIL'} "
            f"(total={actual.total_trades}, executed={actual.executed_trades}, "
            f"cancelled={actual.cancelled_trades}, net_pnl={actual.net_pnl})"
        ),
        mismatches=mismatches,
        details={k: str(v) for k, v in actual_map.items()},
    )


def build_execution_diagnostic(
    record: TradeRecord,
    *,
    trigger_price: object | None = None,
    execution_delay_seconds: object | None = None,
) -> SlippageDiagnostic:
    """Build a slippage diagnostic for an executed Target or SL trade."""
    reason_cf = record.exit_reason.strip().casefold()
    configured = record.target if "target" in reason_cf else record.sl
    return analyze_execution_slippage(
        configured,
        record.exit_price,
        record.trade,
        record.exit_reason,
        trigger_price=trigger_price,
        execution_delay_seconds=execution_delay_seconds,
    )
