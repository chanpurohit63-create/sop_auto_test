"""Decimal-based trading calculation engine for SOPTools QA validation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


ZERO = Decimal("0")
HUNDRED = Decimal("100")
TWO_DP = Decimal("0.01")
_CURRENCY_PREFIX_RE = re.compile(r"^[₹$€£\s]+")


@dataclass(frozen=True)
class LevelResult:
    """Calculated Target or Stoploss price level with validity metadata."""

    kind: str  # "TARGET" or "STOPLOSS"
    trade_side: str
    measurement_type: str
    entry_price: Decimal
    configured_value: Decimal
    calculated_price: Decimal
    is_negative: bool
    is_valid_option_premium: bool
    warning: str = ""


@dataclass(frozen=True)
class TargetSLResult:
    """Paired Target and Stoploss calculation result."""

    target: LevelResult
    stoploss: LevelResult


@dataclass(frozen=True)
class SlippageDiagnostic:
    """Diagnostic comparison between trigger, configured level, and execution price.

    Differences are intentionally classified for investigation rather than
    automatically failing as application bugs.
    """

    exit_reason: str
    trade_side: str
    configured_level: Decimal
    actual_execution_price: Decimal
    price_difference: Decimal
    trigger_price: Decimal | None = None
    execution_delay_seconds: Decimal | None = None
    classification: str = "UNCLASSIFIED"
    note: str = ""


@dataclass(frozen=True)
class QuantityResolution:
    """Resolved executed quantity with ambiguity indicator for Lot Size vs Qty."""

    quantity: Decimal | None
    source: str
    ambiguous: bool = False
    note: str = ""


def to_decimal(value: object, field_name: str = "value") -> Decimal:
    """Convert a string/number/Decimal to a finite Decimal, stripping formatting."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} cannot be a boolean: {value!r}")
    if isinstance(value, Decimal):
        result = value
    else:
        raw = str(value).strip()
        if not raw or raw in {"-", "--", "N/A", "NA", "null", "None"}:
            raise ValueError(f"{field_name} is missing or non-numeric: {value!r}")
        cleaned = _CURRENCY_PREFIX_RE.sub("", raw).replace(",", "").strip()
        if cleaned.startswith("+"):
            cleaned = cleaned[1:].strip()
        try:
            result = Decimal(cleaned)
        except InvalidOperation as error:
            raise ValueError(f"Could not parse {field_name} as Decimal: {value!r}") from error
    if not result.is_finite():
        raise ValueError(f"{field_name} must be finite: {value!r}")
    return result


def quantize_money(value: Decimal, places: Decimal = TWO_DP) -> Decimal:
    """Round a Decimal using standard half-up financial rounding."""
    return value.quantize(places, rounding=ROUND_HALF_UP)


def _normalize_side(trade_side: str) -> str:
    side = str(trade_side).strip().upper()
    if side not in {"BUY", "SELL"}:
        raise ValueError(f"Unsupported trade side: {trade_side!r}. Expected BUY or SELL.")
    return side


def _normalize_measurement_type(measurement_type: str) -> str:
    normalized = str(measurement_type).strip().casefold()
    if normalized in {"point", "points", "pts"}:
        return "Point"
    if normalized in {"percentage", "percent", "%", "pct"}:
        return "Percentage"
    raise ValueError(
        f"Unsupported measurement type: {measurement_type!r}. "
        "Expected 'Point' or 'Percentage'."
    )


def _build_level_result(
    *,
    kind: str,
    trade_side: str,
    measurement_type: str,
    entry_price: Decimal,
    configured_value: Decimal,
    calculated_price: Decimal,
    is_option: bool,
) -> LevelResult:
    warnings: list[str] = []
    if configured_value == ZERO:
        warnings.append(f"Configured {kind.lower()} is zero.")
    elif configured_value < ZERO:
        warnings.append(f"Configured {kind.lower()} is negative ({configured_value}).")

    is_negative = calculated_price < ZERO
    is_valid_option = not (is_option and is_negative)
    if is_negative:
        warnings.append(
            f"Calculated {kind.lower()} ({calculated_price}) is negative; "
            "option premiums cannot be negative (unachievable configuration)."
        )

    return LevelResult(
        kind=kind,
        trade_side=trade_side,
        measurement_type=measurement_type,
        entry_price=entry_price,
        configured_value=configured_value,
        calculated_price=calculated_price,
        is_negative=is_negative,
        is_valid_option_premium=is_valid_option,
        warning=" ".join(warnings),
    )


def calculate_target(
    entry_price: object,
    target_value: object,
    trade_side: str,
    measurement_type: str = "Point",
    *,
    is_option: bool = True,
    places: Decimal | None = None,
) -> LevelResult:
    """Calculate expected Target price without silently altering negative configs."""
    entry = to_decimal(entry_price, "entry_price")
    target = to_decimal(target_value, "target_value")
    side = _normalize_side(trade_side)
    mode = _normalize_measurement_type(measurement_type)

    delta = target if mode == "Point" else (entry * target / HUNDRED)
    price = entry + delta if side == "BUY" else entry - delta
    if places is not None:
        price = quantize_money(price, places)

    return _build_level_result(
        kind="TARGET",
        trade_side=side,
        measurement_type=mode,
        entry_price=entry,
        configured_value=target,
        calculated_price=price,
        is_option=is_option,
    )


def calculate_stoploss(
    entry_price: object,
    stoploss_value: object,
    trade_side: str,
    measurement_type: str = "Point",
    *,
    is_option: bool = True,
    places: Decimal | None = None,
) -> LevelResult:
    """Calculate expected Stoploss price without silently altering negative configs."""
    entry = to_decimal(entry_price, "entry_price")
    sl = to_decimal(stoploss_value, "stoploss_value")
    side = _normalize_side(trade_side)
    mode = _normalize_measurement_type(measurement_type)

    delta = sl if mode == "Point" else (entry * sl / HUNDRED)
    price = entry - delta if side == "BUY" else entry + delta
    if places is not None:
        price = quantize_money(price, places)

    return _build_level_result(
        kind="STOPLOSS",
        trade_side=side,
        measurement_type=mode,
        entry_price=entry,
        configured_value=sl,
        calculated_price=price,
        is_option=is_option,
    )


def calculate_target_and_stoploss(
    entry_price: object,
    target_value: object,
    stoploss_value: object,
    trade_side: str,
    measurement_type: str = "Point",
    *,
    is_option: bool = True,
    places: Decimal | None = None,
) -> TargetSLResult:
    """Calculate both Target and Stoploss levels for a trade."""
    return TargetSLResult(
        target=calculate_target(
            entry_price,
            target_value,
            trade_side,
            measurement_type,
            is_option=is_option,
            places=places,
        ),
        stoploss=calculate_stoploss(
            entry_price,
            stoploss_value,
            trade_side,
            measurement_type,
            is_option=is_option,
            places=places,
        ),
    )


def calculate_pnl(
    entry_price: object,
    exit_price: object,
    quantity: object,
    trade_side: str,
    *,
    round_result: bool = False,
) -> Decimal:
    """Calculate exact Decimal PnL using actual executed quantity.

    BUY:  (Exit Price - Entry Price) * Quantity
    SELL: (Entry Price - Exit Price) * Quantity
    """
    entry = to_decimal(entry_price, "entry_price")
    exit_ = to_decimal(exit_price, "exit_price")
    qty = to_decimal(quantity, "quantity")
    if qty < ZERO:
        raise ValueError(f"quantity cannot be negative: {qty}")
    side = _normalize_side(trade_side)

    raw_pnl = (exit_ - entry) * qty if side == "BUY" else (entry - exit_) * qty
    return quantize_money(raw_pnl) if round_result else raw_pnl


def resolve_executed_quantity(
    record: dict[str, object],
    *,
    lot_multiplier: object | None = None,
) -> QuantityResolution:
    """Resolve executed quantity without blindly equating Lot Size and Quantity."""
    for key in ("quantity", "Quantity", "qty", "Qty", "executed_quantity", "Executed Quantity"):
        raw = record.get(key)
        if raw is not None and str(raw).strip() not in {"", "-", "None"}:
            return QuantityResolution(
                quantity=to_decimal(raw, key),
                source=key,
                ambiguous=False,
            )

    lot_raw = None
    lot_key = ""
    for key in ("lot_size", "Lot Size", "lot", "Lot"):
        raw = record.get(key)
        if raw is not None and str(raw).strip() not in {"", "-", "None"}:
            lot_raw = raw
            lot_key = key
            break

    if lot_raw is not None and lot_multiplier is not None:
        lots = to_decimal(lot_raw, lot_key)
        multiplier = to_decimal(lot_multiplier, "lot_multiplier")
        return QuantityResolution(
            quantity=lots * multiplier,
            source=f"{lot_key} * lot_multiplier({multiplier})",
            ambiguous=False,
        )

    if lot_raw is not None:
        return QuantityResolution(
            quantity=None,
            source=lot_key,
            ambiguous=True,
            note=(
                f"Only {lot_key}={lot_raw!r} was provided without an explicit "
                "executed Quantity or lot_multiplier; refusing to assume "
                "Lot Size equals Quantity."
            ),
        )

    return QuantityResolution(
        quantity=None,
        source="",
        ambiguous=True,
        note="Neither executed Quantity nor Lot Size was present on the trade record.",
    )


def analyze_execution_slippage(
    configured_level: object,
    actual_execution_price: object,
    trade_side: str,
    exit_reason: str,
    *,
    trigger_price: object | None = None,
    execution_delay_seconds: object | None = None,
) -> SlippageDiagnostic:
    """Report trigger/level/execution differences without auto-failing as a bug."""
    side = _normalize_side(trade_side)
    level = to_decimal(configured_level, "configured_level")
    actual = to_decimal(actual_execution_price, "actual_execution_price")
    trigger = (
        None if trigger_price is None else to_decimal(trigger_price, "trigger_price")
    )
    delay = (
        None
        if execution_delay_seconds is None
        else to_decimal(execution_delay_seconds, "execution_delay_seconds")
    )
    diff = actual - level

    if diff == ZERO:
        classification = "EXACT_MATCH"
        note = "Execution matched configured level exactly."
    elif (side == "BUY" and diff > ZERO) or (side == "SELL" and diff < ZERO):
        classification = "FAVORABLE_SLIPPAGE"
        note = (
            f"Executed {abs(diff)} points better than configured {exit_reason} "
            f"level (side={side}). Confirm tick/delay model before flagging as a bug."
        )
    else:
        classification = "ADVERSE_SLIPPAGE"
        note = (
            f"Executed {abs(diff)} points worse than configured {exit_reason} "
            f"level (side={side}). Investigate next-tick fill, delay, or spread."
        )

    return SlippageDiagnostic(
        exit_reason=str(exit_reason).strip(),
        trade_side=side,
        configured_level=level,
        actual_execution_price=actual,
        price_difference=diff,
        trigger_price=trigger,
        execution_delay_seconds=delay,
        classification=classification,
        note=note,
    )
