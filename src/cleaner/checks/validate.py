"""Finds invalid, missing, duplicate and negative values."""

import warnings
from collections import defaultdict

import numpy as np
import pandas as pd

from cleaner.checks.fuzzy import similar_groups
from cleaner.constants import EMAIL_PATTERN, NUMBER_TYPES
from cleaner.rules.dates import is_standard_date
from cleaner.rules.ids import id_regex
from cleaner.rules.phone import BD_PHONE


def find_invalid(series, spec):
    kind = spec.get("type", "text")
    bad = pd.Series(False, index=series.index)
    if kind in NUMBER_TYPES:
        numbers = pd.to_numeric(series, errors="coerce").astype(float)
        bad = numbers.isna() | np.isinf(numbers)
        if kind == "whole_number":
            bad |= numbers % 1 != 0
        if spec.get("positive"):
            bad |= numbers <= 0
        if spec.get("min") is not None:
            bad |= numbers < spec["min"]
        if spec.get("max") is not None:
            bad |= numbers > spec["max"]
    elif kind == "email":
        bad = ~series.str.match(EMAIL_PATTERN)
    elif kind == "date" and spec.get("standardise"):
        keep = bool(spec.get("keep_time"))
        bad = ~series.map(lambda v: is_standard_date(v, keep)).astype(bool)
    elif kind == "date":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            bad = pd.to_datetime(series, format=spec.get("format") or "mixed", errors="coerce").isna()
    if spec.get("allowed"):
        bad |= ~series.str.casefold().isin([a.casefold() for a in spec["allowed"]])
    if spec.get("phone") == "bd":
        bad |= ~series.str.fullmatch(BD_PHONE)
    if spec.get("id_format"):
        bad |= ~series.str.fullmatch(id_regex(spec["id_format"]))
    if spec.get("pattern"):
        bad |= ~series.str.fullmatch(spec["pattern"])
    return bad & (series != "")


def comparison_key(series, how):
    if how == "exact":
        return series
    if how == "digits_only":
        return series.str.replace(r"\D", "", regex=True)
    return series.str.casefold().str.split().str.join(" ")


def validate_rows(df, settings):
    """Return (rejects, reviews, flags), each {row: [reasons]}."""
    rejects, reviews, flags = defaultdict(list), defaultdict(list), defaultdict(list)

    def record(rows, reason, action):
        if action == "ignore":
            return
        target = {"reject": rejects, "review": reviews, "flag": flags}[action]
        for row in rows:
            target[row].append(reason)

    present = {c: s for c, s in settings["columns"].items() if c in df.columns}

    for column, spec in present.items():
        record(df.index[df[column] == ""], f"Missing {column}", spec.get("missing", "ignore"))
        record(df.index[find_invalid(df[column], spec)], f"Invalid {column}",
               spec.get("invalid", "ignore"))
        if spec.get("type") in NUMBER_TYPES:
            numbers = pd.to_numeric(df[column], errors="coerce").astype(float)
            record(df.index[(numbers < 0) & np.isfinite(numbers)],
                   spec.get("negative_note") or f"Negative {column}", spec.get("negative", "ignore"))

    checks = [([c], s.get("duplicate", "ignore"), f"Duplicate {c}", None) for c, s in present.items()]
    for group in settings.get("duplicate_groups", []):
        cols = group["columns"]
        if all(c in present for c in cols) and all(c in present for c in group.get("same", []) + group.get("same_any", [])):
            if group.get("similar"):
                label = f"Possible duplicate (similar {' + '.join(cols)}" + (
                    "".join([f", same {' + '.join(group['same'])}" if group.get("same") else "",
                             f", same {' or '.join(group['same_any'])}" if group.get("same_any") else "", ")"]))
            else:
                label = f"Possible duplicate (same {' + '.join(cols)})"
            checks.append((cols, group.get("action", "flag"), label, group if group.get("similar") else None))

    # Rejecting checks run first, so a flag never points to a row that is later removed.
    checks.sort(key=lambda check: check[1] != "reject")
    for cols, action, reason, fuzzy in checks:
        if action == "ignore":
            continue
        # "review" compares ALL rows, rejected ones too, so no problem goes unreported.
        candidates = df if action == "review" else df.loc[~df.index.isin(list(rejects))]
        if fuzzy:
            groups, _ = similar_groups(
                candidates, cols, fuzzy.get("same", []), float(fuzzy["similar"]),
                lambda series: comparison_key(series, "ignore_case"), fuzzy.get("ignore_words", []), fuzzy.get("same_any", []))
        else:
            keys = pd.DataFrame(
                {c: comparison_key(candidates[c], present[c].get("compare", "ignore_case")) for c in cols},
                index=candidates.index)
            keys = keys[(keys != "").all(axis=1)]
            same = defaultdict(list)
            for row, key in zip(keys.index, keys.itertuples(index=False, name=None)):
                same[key].append(row)
            groups = same.values()
        for rows in groups:
            if len(rows) < 2:
                continue
            if action == "review":
                where = ", ".join(map(str, rows[:10]))
                record(rows, f"{reason}, found on rows {where}", action)
            else:
                for row in rows[1:]:
                    record([row], f"{reason}, first seen on row {rows[0]}", action)

    return rejects, reviews, flags
