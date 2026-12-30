"""Assertion helpers producing clear diagnostics for SOPTools QA tests."""

from __future__ import annotations

from utils.trade_validator import ValidationResult


def assert_validation_passed(result: ValidationResult, context: str = "") -> None:
    """Assert a ValidationResult passed, formatting mismatches and missing fields."""
    if result.passed:
        return
    parts = [result.summary]
    if context:
        parts.insert(0, context)
    if result.mismatches:
        parts.append(f"Mismatches: {result.mismatches}")
    if result.missing_fields:
        parts.append(f"Missing fields: {result.missing_fields}")
    if result.warnings:
        parts.append(f"Warnings: {result.warnings}")
    raise AssertionError(" | ".join(parts))
