"""Builds the cleaned, review and errors tables from the findings."""

import re

import pandas as pd

from cleaner.checks.validate import find_invalid
from cleaner.constants import FLAGS, NUMBER_TYPES, REASON, REVIEW, ROW


def _would_lose(values):
    """True if writing the column as numbers would change what a value says: a leading + or a leading
    zero (codes, IDs, phone numbers), or more digits than a computer number holds.
    A stray "02" in a column of quantities is only padding."""
    text = values[values != ""].astype(str)
    digits = text.str.replace(r"[eE].*|\D", "", regex=True).str.lstrip("0").str.len()
    zero_led = text.str.match(r"-?0\d")
    return bool((digits > 15).any() or text.str.startswith("+").any() or text.str.match(r"-?0\d\d").any()
                or (zero_led.any() and zero_led.mean() >= 0.1))


_WHOLE = re.compile(r"[+-]?\d+")


def _keep_as_text(text):
    """True if writing this as a computer decimal would visibly change it: a long ID (10 digits or
    more would gain ".0") or scientific notation ("4.42E+11" would gain digits nobody typed)."""
    if _WHOLE.fullmatch(text):
        return len(text.lstrip("+-")) >= 10
    return "e" in text.lower() or "e" in repr(float(text))


def _as_numbers(values, integer_if_whole):
    """The column as numbers, or unchanged when that would alter what a cell shows.
    Whole numbers are never read through a computer decimal, also not beside empty cells."""
    texts = [str(v) for v in values]
    filled = [t for t in texts if t != ""]
    if all(_WHOLE.fullmatch(t) for t in filled):
        return pd.array([int(t) if t else pd.NA for t in texts], dtype="Int64")
    if any(_keep_as_text(t) for t in filled):
        return values
    numbers = pd.to_numeric(values, errors="coerce")
    whole = numbers.notna().any() and (numbers.dropna() % 1 == 0).all()
    return numbers.astype("Int64") if integer_if_whole and whole else numbers


def build_results(df, original, settings, rejects, reviews, flags):
    rejected = df.index.isin(list(rejects))
    in_review = df.index.isin(list(reviews)) & ~rejected  # reject wins over review
    processed = df.loc[~rejected & ~in_review].copy()

    # Review rows retain their validation problem, but safe automatic fixes
    # remain useful to the person reviewing them. Rejected rows stay original.
    review = df.loc[in_review].copy()
    review.insert(0, ROW, review.index)
    review[REVIEW] = ["; ".join(reviews[row] + flags.get(row, [])) for row in review.index]
    processed.insert(0, ROW, processed.index)
    processed[FLAGS] = ["; ".join(flags.get(row, [])) for row in processed.index]

    for column, spec in settings["columns"].items():
        kind = spec.get("type")
        if column not in processed.columns or kind not in NUMBER_TYPES:
            continue
        values = processed[column]
        # Convert only if every kept value is good. Flagged bad values stay as they are.
        if not find_invalid(values, spec).any() and not _would_lose(values):
            processed[column] = _as_numbers(values, kind == "whole_number" or spec.get("integer_if_whole"))

    errors = original.loc[rejected].copy()
    errors.insert(0, ROW, errors.index)
    errors[REASON] = ["; ".join(rejects[row] + reviews.get(row, [])) for row in errors.index]
    return processed, review, errors
