"""Pure Decimal strategy-logic validators for all 5 SOPTools Scalping modes.

Covers the official Description rules for:
  1. Single            (1-3 targets sharing one SL, per-target lots)
  2. Fixed Target      (averaging entries sharing one Target, exit-all + new cycle)
  3. Entry Wise Target (independent per-entry Target & Re-entry, individual exits)
  4. Entry Wise SL     (individual SL focus + optional overall Fixed Target exit-all)
  5. Average Target    (dynamic weighted-average entry +/- target, exit-all + new cycle)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from utils.history_parser import TradeRecord
from utils.trade_calculator import (
    ZERO,
    calculate_stoploss,
    calculate_target,
    quantize_money,
    to_decimal,
)
from utils.trade_validator import ValidationResult


# Spec/documentation ambiguities observed in SOPTools' own Description page.
# Kept separate so QA distinguishes doc typos from live engine bugs.
SPEC_DOC_NOTES: dict[str, str] = {
    "Fixed Target": (
        "SELL example says 'Exit all at 90. Then new cycle starts: Entry 110 -> "
        "Target 100 -> Re-entry 120' (110 appears copy-pasted from BUY; expected "
        "new cycle around exit price 90 -> Target 80 -> Re-entry 100)."
    ),
    "Entry Wise SL": (
        "BUY note says 'If SL hits -> re-enter at higher level' while Level_1 SL=90 "
        "is lower than Entry=100 (and Level_2 Entry=110). SELL note says 'lower "
        "level' while SL=110 is higher. Verify actual Mock Trade trigger direction."
    ),
    "Average Target": (
        "BUY new-cycle note jumps from Exit=100 to 'Entry 110 + 100 -> Avg=105 -> "
        "Exit=115'. Verify live cycle-reset entry price on Mock Trade execution."
    ),
}


@dataclass(frozen=True)
class StrategyLeg:
    """Normalized view of a single Trade History leg used by rule validators."""

    entry_price: Decimal
    exit_price: Decimal | None
    target: Decimal | None
    sl: Decimal | None
    quantity: Decimal | None
    lot: Decimal | None
    exit_reason: str
    entry_time: str
    exit_time: str
    label: str


def _opt_decimal(raw: str, field_name: str) -> Decimal | None:
    text = (raw or "").strip()
    if not text or text in {"-", "--", "N/A", "NA", "None"}:
        return None
    return to_decimal(text, field_name)


def _to_legs(records: list[TradeRecord]) -> list[StrategyLeg]:
    legs: list[StrategyLeg] = []
    for idx, rec in enumerate(records, start=1):
        if rec.is_cancelled:
            continue
        legs.append(
            StrategyLeg(
                entry_price=to_decimal(rec.entry_price, "entry_price"),
                exit_price=_opt_decimal(rec.exit_price, "exit_price"),
                target=_opt_decimal(rec.target, "target"),
                sl=_opt_decimal(rec.sl, "sl"),
                quantity=_opt_decimal(rec.quantity, "quantity"),
                lot=_opt_decimal(rec.lot_size, "lot_size"),
                exit_reason=rec.exit_reason.strip(),
                entry_time=rec.entry_time.strip(),
                exit_time=rec.exit_time.strip(),
                label=rec.s_no or f"leg_{idx}",
            )
        )
    return legs


def _normalize_side(trade_side: str) -> str:
    side = str(trade_side).strip().upper()
    if side not in {"BUY", "SELL"}:
        raise ValueError(f"Unsupported trade side: {trade_side!r}")
    return side


def _close(a: Decimal, b: Decimal, tolerance: Decimal) -> bool:
    return abs(a - b) <= tolerance


def _weighted_average_entry(legs: list[StrategyLeg]) -> tuple[Decimal, str]:
    """Compute weighted average by quantity (or lot), else unweighted mean."""
    if all(leg.quantity is not None and leg.quantity > ZERO for leg in legs):
        total_qty = sum((leg.quantity for leg in legs), ZERO)  # type: ignore[misc]
        weighted_sum = sum((leg.entry_price * leg.quantity for leg in legs), ZERO)  # type: ignore[operator]
        return weighted_sum / total_qty, "quantity_weighted"

    if all(leg.lot is not None and leg.lot > ZERO for leg in legs):
        total_lot = sum((leg.lot for leg in legs), ZERO)  # type: ignore[misc]
        weighted_sum = sum((leg.entry_price * leg.lot for leg in legs), ZERO)  # type: ignore[operator]
        return weighted_sum / total_lot, "lot_weighted"

    total = sum((leg.entry_price for leg in legs), ZERO)
    return total / Decimal(len(legs)), "unweighted_mean"


def validate_single_mode_trades(
    records: list[TradeRecord],
    *,
    trade_side: str,
    target_values: list[object] | tuple[object, ...],
    sl_value: object,
    lot_values: list[object] | tuple[object, ...] | None = None,
    measurement_type: str = "Point",
    is_option: bool = True,
    tolerance: Decimal = Decimal("0"),
) -> ValidationResult:
    """Validate Single mode: 1-3 targets sharing one SL, optional per-target lots."""
    side = _normalize_side(trade_side)
    if not (1 <= len(target_values) <= 3):
        raise ValueError("Single mode supports between 1 and 3 target levels.")
    if lot_values is not None and len(lot_values) != len(target_values):
        raise ValueError("lot_values length must match target_values length.")

    legs = _to_legs(records)
    if not legs:
        return ValidationResult(
            passed=False,
            summary="Single mode validation: NO executed legs.",
            missing_fields=["executed_legs"],
        )

    mismatches: dict[str, tuple[Any, Any]] = {}
    warnings: list[str] = []

    base_entry = legs[0].entry_price
    expected_sl = calculate_stoploss(
        base_entry, sl_value, side, measurement_type, is_option=is_option
    )
    if expected_sl.warning:
        warnings.append(expected_sl.warning)

    expected_targets: list[Decimal] = []
    for idx, tval in enumerate(target_values, start=1):
        calc_t = calculate_target(
            base_entry, tval, side, measurement_type, is_option=is_option
        )
        expected_targets.append(calc_t.calculated_price)
        if calc_t.warning:
            warnings.append(f"Target_{idx}: {calc_t.warning}")

    if len(legs) != len(target_values):
        mismatches["leg_count"] = (len(target_values), len(legs))

    for idx, leg in enumerate(legs):
        if not _close(leg.entry_price, base_entry, tolerance):
            mismatches[f"{leg.label}.entry_price"] = (base_entry, leg.entry_price)
        if leg.sl is not None and not _close(leg.sl, expected_sl.calculated_price, tolerance):
            mismatches[f"{leg.label}.shared_sl"] = (expected_sl.calculated_price, leg.sl)
        if idx < len(expected_targets) and leg.target is not None:
            if not _close(leg.target, expected_targets[idx], tolerance):
                mismatches[f"{leg.label}.target_{idx + 1}"] = (
                    expected_targets[idx],
                    leg.target,
                )
        if lot_values is not None and idx < len(lot_values) and leg.lot is not None:
            exp_lot = to_decimal(lot_values[idx], f"lot_{idx + 1}")
            if not _close(leg.lot, exp_lot, tolerance):
                mismatches[f"{leg.label}.lot_{idx + 1}"] = (exp_lot, leg.lot)

    # Check exit-all invariant when shared SL is hit.
    sl_exits = [leg for leg in legs if "sl" in leg.exit_reason.casefold()]
    if sl_exits:
        non_sl_exits = [leg.label for leg in legs if "sl" not in leg.exit_reason.casefold()]
        if non_sl_exits and len(sl_exits) != len(legs):
            warnings.append(
                f"SL hit on {[l.label for l in sl_exits]}, while {non_sl_exits} "
                "exited with another reason; confirm those targets had not already hit earlier."
            )

    passed = not mismatches
    return ValidationResult(
        passed=passed,
        summary=(
            f"Single mode validation: {'PASS' if passed else 'FAIL'} "
            f"(legs={len(legs)}, expected_targets={len(target_values)}, shared_sl={expected_sl.calculated_price})"
        ),
        mismatches=mismatches,
        warnings=warnings,
        details={
            "base_entry": str(base_entry),
            "expected_shared_sl": str(expected_sl.calculated_price),
            "expected_targets": [str(t) for t in expected_targets],
        },
    )


def validate_fixed_target_cycles(
    records: list[TradeRecord],
    *,
    trade_side: str,
    target_offset: object,
    reentry_offset: object | None = None,
    measurement_type: str = "Point",
    is_option: bool = True,
    tolerance: Decimal = Decimal("0"),
) -> ValidationResult:
    """Validate Fixed Target: shared Target per cycle, averaging re-entries, exit-all."""
    side = _normalize_side(trade_side)
    legs = _to_legs(records)
    if not legs:
        return ValidationResult(
            passed=False,
            summary="Fixed Target validation: NO executed legs.",
            missing_fields=["executed_legs"],
        )

    mismatches: dict[str, tuple[Any, Any]] = {}
    warnings: list[str] = []

    first_entry = legs[0].entry_price
    expected_shared_target = calculate_target(
        first_entry, target_offset, side, measurement_type, is_option=is_option
    )
    if expected_shared_target.warning:
        warnings.append(expected_shared_target.warning)

    for idx, leg in enumerate(legs):
        if leg.target is not None and not _close(
            leg.target, expected_shared_target.calculated_price, tolerance
        ):
            mismatches[f"{leg.label}.shared_target"] = (
                expected_shared_target.calculated_price,
                leg.target,
            )

        if idx > 0:
            prev_entry = legs[idx - 1].entry_price
            if side == "BUY" and leg.entry_price >= prev_entry:
                mismatches[f"{leg.label}.reentry_direction"] = (
                    f"< {prev_entry}",
                    leg.entry_price,
                )
            elif side == "SELL" and leg.entry_price <= prev_entry:
                mismatches[f"{leg.label}.reentry_direction"] = (
                    f"> {prev_entry}",
                    leg.entry_price,
                )
            if reentry_offset is not None:
                step = to_decimal(reentry_offset, "reentry_offset")
                exp_entry = prev_entry - step if side == "BUY" else prev_entry + step
                if not _close(leg.entry_price, exp_entry, tolerance):
                    mismatches[f"{leg.label}.reentry_price"] = (exp_entry, leg.entry_price)

    exit_times = {leg.exit_time for leg in legs if leg.exit_time}
    if len(exit_times) > 1:
        warnings.append(
            f"Fixed Target legs exited at different times: {sorted(exit_times)}. "
            "Confirm whether they belong to separate cycles."
        )

    passed = not mismatches
    return ValidationResult(
        passed=passed,
        summary=(
            f"Fixed Target validation: {'PASS' if passed else 'FAIL'} "
            f"(legs={len(legs)}, shared_target={expected_shared_target.calculated_price})"
        ),
        mismatches=mismatches,
        warnings=warnings,
        details={
            "first_entry": str(first_entry),
            "expected_shared_target": str(expected_shared_target.calculated_price),
        },
    )


def validate_entry_wise_target_ladder(
    records: list[TradeRecord],
    *,
    trade_side: str,
    target_offset: object,
    reentry_offset: object | None = None,
    measurement_type: str = "Point",
    is_option: bool = True,
    max_trades_per_day: int | None = None,
    tolerance: Decimal = Decimal("0"),
) -> ValidationResult:
    """Validate Entry Wise Target: each entry owns its own standalone Target."""
    side = _normalize_side(trade_side)
    legs = _to_legs(records)
    if not legs:
        return ValidationResult(
            passed=False,
            summary="Entry Wise Target validation: NO executed legs.",
            missing_fields=["executed_legs"],
        )

    mismatches: dict[str, tuple[Any, Any]] = {}
    warnings: list[str] = []

    if max_trades_per_day is not None and len(legs) > max_trades_per_day:
        mismatches["max_trades_per_day"] = (max_trades_per_day, len(legs))

    for leg in legs:
        exp_target = calculate_target(
            leg.entry_price, target_offset, side, measurement_type, is_option=is_option
        )
        if exp_target.warning:
            warnings.append(f"{leg.label}: {exp_target.warning}")
        if leg.target is not None and not _close(
            leg.target, exp_target.calculated_price, tolerance
        ):
            mismatches[f"{leg.label}.target"] = (exp_target.calculated_price, leg.target)

    if reentry_offset is not None and len(legs) > 1:
        step = to_decimal(reentry_offset, "reentry_offset")
        for idx in range(1, len(legs)):
            prev_entry = legs[idx - 1].entry_price
            expected_next = prev_entry - step if side == "BUY" else prev_entry + step
            if not _close(legs[idx].entry_price, expected_next, tolerance):
                warnings.append(
                    f"{legs[idx].label}: entry {legs[idx].entry_price} differs from "
                    f"sequential ladder level {expected_next} (may be a reactivated level)."
                )

    passed = not mismatches
    return ValidationResult(
        passed=passed,
        summary=(
            f"Entry Wise Target validation: {'PASS' if passed else 'FAIL'} "
            f"(legs={len(legs)}, mismatches={len(mismatches)})"
        ),
        mismatches=mismatches,
        warnings=warnings,
    )


def validate_entry_wise_sl_ladder(
    records: list[TradeRecord],
    *,
    trade_side: str,
    target_offset: object,
    sl_offset: object,
    fixed_target_price: object | None = None,
    measurement_type: str = "Point",
    is_option: bool = True,
    tolerance: Decimal = Decimal("0"),
) -> ValidationResult:
    """Validate Entry Wise SL: per-entry SL & Target plus optional Fixed Target exit-all."""
    side = _normalize_side(trade_side)
    legs = _to_legs(records)
    if not legs:
        return ValidationResult(
            passed=False,
            summary="Entry Wise SL validation: NO executed legs.",
            missing_fields=["executed_legs"],
        )

    mismatches: dict[str, tuple[Any, Any]] = {}
    warnings: list[str] = [SPEC_DOC_NOTES["Entry Wise SL"]]
    fixed_target = (
        None
        if fixed_target_price is None
        else to_decimal(fixed_target_price, "fixed_target_price")
    )

    for leg in legs:
        exp_t = calculate_target(
            leg.entry_price, target_offset, side, measurement_type, is_option=is_option
        )
        exp_sl = calculate_stoploss(
            leg.entry_price, sl_offset, side, measurement_type, is_option=is_option
        )
        if leg.target is not None and not _close(
            leg.target, exp_t.calculated_price, tolerance
        ):
            mismatches[f"{leg.label}.target"] = (exp_t.calculated_price, leg.target)
        if leg.sl is not None and not _close(leg.sl, exp_sl.calculated_price, tolerance):
            mismatches[f"{leg.label}.sl"] = (exp_sl.calculated_price, leg.sl)

        if fixed_target is not None and leg.exit_price is not None:
            if "fixed" in leg.exit_reason.casefold() and not _close(
                leg.exit_price, fixed_target, tolerance
            ):
                warnings.append(
                    f"{leg.label} exited via '{leg.exit_reason}' at {leg.exit_price} "
                    f"vs configured Fixed Target {fixed_target} (check slippage/tick model)."
                )

    passed = not mismatches
    return ValidationResult(
        passed=passed,
        summary=(
            f"Entry Wise SL validation: {'PASS' if passed else 'FAIL'} "
            f"(legs={len(legs)}, fixed_target={fixed_target})"
        ),
        mismatches=mismatches,
        warnings=warnings,
        details={"fixed_target_price": str(fixed_target) if fixed_target is not None else None},
    )


def validate_average_target_cycles(
    records: list[TradeRecord],
    *,
    trade_side: str,
    target_offset: object,
    measurement_type: str = "Point",
    is_option: bool = True,
    tolerance: Decimal = Decimal("0.01"),
) -> ValidationResult:
    """Validate Average Target: dynamic weighted average entry +/- target offset."""
    side = _normalize_side(trade_side)
    legs = _to_legs(records)
    if not legs:
        return ValidationResult(
            passed=False,
            summary="Average Target validation: NO executed legs.",
            missing_fields=["executed_legs"],
        )

    mismatches: dict[str, tuple[Any, Any]] = {}
    warnings: list[str] = []

    avg_entry, avg_method = _weighted_average_entry(legs)
    avg_rounded = quantize_money(avg_entry)
    exp_target = calculate_target(
        avg_entry, target_offset, side, measurement_type, is_option=is_option
    )
    expected_exit = quantize_money(exp_target.calculated_price)
    if exp_target.warning:
        warnings.append(exp_target.warning)

    for leg in legs:
        if leg.target is not None and not _close(leg.target, expected_exit, tolerance):
            mismatches[f"{leg.label}.average_target"] = (expected_exit, leg.target)

    exit_times = {leg.exit_time for leg in legs if leg.exit_time}
    if len(exit_times) > 1:
        warnings.append(
            f"Average Target legs exited at different times: {sorted(exit_times)}."
        )

    passed = not mismatches
    return ValidationResult(
        passed=passed,
        summary=(
            f"Average Target validation: {'PASS' if passed else 'FAIL'} "
            f"(avg_entry={avg_rounded} [{avg_method}], expected_target={expected_exit})"
        ),
        mismatches=mismatches,
        warnings=warnings,
        details={
            "average_entry": str(avg_rounded),
            "average_method": avg_method,
            "expected_target": str(expected_exit),
        },
    )


def validate_strategy_rules(
    strategy_name: str,
    records: list[TradeRecord],
    *,
    trade_side: str,
    target_offset: object,
    sl_offset: object | None = None,
    measurement_type: str = "Point",
    is_option: bool = True,
    tolerance: Decimal = Decimal("0.01"),
) -> ValidationResult:
    """Dispatch to the strategy-specific rule validator by Scalping Target Selection."""
    normalized = strategy_name.strip().casefold()
    if normalized == "single":
        return validate_single_mode_trades(
            records,
            trade_side=trade_side,
            target_values=[target_offset],
            sl_value=sl_offset if sl_offset is not None else target_offset,
            measurement_type=measurement_type,
            is_option=is_option,
            tolerance=tolerance,
        )
    if normalized == "fixed target":
        return validate_fixed_target_cycles(
            records,
            trade_side=trade_side,
            target_offset=target_offset,
            reentry_offset=sl_offset,
            measurement_type=measurement_type,
            is_option=is_option,
            tolerance=tolerance,
        )
    if normalized == "entry wise target":
        return validate_entry_wise_target_ladder(
            records,
            trade_side=trade_side,
            target_offset=target_offset,
            reentry_offset=sl_offset,
            measurement_type=measurement_type,
            is_option=is_option,
            tolerance=tolerance,
        )
    if normalized == "entry wise sl":
        return validate_entry_wise_sl_ladder(
            records,
            trade_side=trade_side,
            target_offset=target_offset,
            sl_offset=sl_offset if sl_offset is not None else target_offset,
            measurement_type=measurement_type,
            is_option=is_option,
            tolerance=tolerance,
        )
    if normalized == "average target":
        return validate_average_target_cycles(
            records,
            trade_side=trade_side,
            target_offset=target_offset,
            measurement_type=measurement_type,
            is_option=is_option,
            tolerance=tolerance,
        )
    raise ValueError(f"Unsupported Scalping strategy name: {strategy_name!r}")
