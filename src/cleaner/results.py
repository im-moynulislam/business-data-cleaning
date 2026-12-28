"""Builds the cleaned, review and errors tables from the findings."""


import pandas as pd

from cleaner.checks.validate import find_invalid
from cleaner.constants import FLAGS, NUMBER_TYPES, REASON, REVIEW, ROW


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
        if not find_invalid(values, spec).any():
            numbers = pd.to_numeric(values, errors="coerce")
            whole = numbers.notna().any() and (numbers.dropna() % 1 == 0).all()
            if kind == "whole_number" or (spec.get("integer_if_whole") and whole):
                processed[column] = numbers.astype("Int64")
            else:
                processed[column] = numbers

    errors = original.loc[rejected].copy()
    errors.insert(0, ROW, errors.index)
    errors[REASON] = ["; ".join(rejects[row] + reviews.get(row, [])) for row in errors.index]
    return processed, review, errors
