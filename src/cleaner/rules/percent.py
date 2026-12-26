"""Discounts written as a percent become an amount."""

import re
from decimal import Decimal

from cleaner.rules.changes import merge_changes
from cleaner.rules.numbers import round_half_up


PERCENT = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*(?:%|percent|pct)")


def apply_percent(cleaned, original, changes, settings):
    """A discount written as 10% (or 0.1) becomes the amount, from quantity * unit_price."""
    cleaned, updates = cleaned.copy(), []
    for column, spec in settings["columns"].items():
        rule = spec.get("percent_of")
        if not rule or column not in cleaned.columns or not all(c in cleaned.columns for c in rule["columns"]):
            continue
        places = rule.get("round_to", 0)
        for row, value in cleaned[column][cleaned[column] != ""].items():
            match = PERCENT.fullmatch(value)
            if match:
                percent = Decimal(match.group(1))
            elif rule.get("fractions") and re.fullmatch(r"0?\.\d+", value) and Decimal(value) > 0:
                percent = Decimal(value) * 100
            else:
                continue
            try:
                base = Decimal(1)
                for other in rule["columns"]:
                    base *= Decimal(cleaned.at[row, other])
            except (ArithmeticError, ValueError):
                continue
            if not base.is_finite():
                continue
            amount = format(round_half_up(base * percent / 100, places), "f")
            cleaned.at[row, column] = amount
            updates.append((row, column, amount, f"percent turned into an amount: {value} of {base:f} = {amount}"))
    return cleaned, merge_changes(changes, updates, original)
