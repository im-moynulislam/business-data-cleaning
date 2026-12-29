"""Merging rows that are the same person or company into one record (duplicate_groups with "action": "merge")."""

import re
from collections import defaultdict

import pandas as pd

from cleaner.checks.fuzzy import similar_groups
from cleaner.checks.validate import comparison_key
from cleaner.rules.changes import merge_changes
from cleaner.rules.unicode import words_only

MERGED_FROM = "_merged_from"
TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "sir", "md", "mx"}
BLOCK_TERMS = ("unsub", "opt_out", "optout", "opted_out", "optedout", "do_not", "donot", "no_contact", "dnc", "bounce")
CONSENT_TERMS = ("opt_in", "optin", "opted_in", "optedin", "consent", "subscribed")
BLOCKED = {"yes", "y", "true", "1", "x", "unsubscribed", "opted out", "do not contact", "bounced"}
NOT_BLOCKED = {"no", "n", "false", "0"}
REFUSED = {"no", "n", "false", "0", "unsubscribed", "opted out"}
CONSENTED = {"yes", "y", "true", "1", "x", "subscribed", "opted in"}


def _clusters(df, group, present):
    cols = group["columns"]
    if group.get("similar"):
        found, _ = similar_groups(df, cols, group.get("same", []), float(group["similar"]),
                                  lambda series: comparison_key(series, "ignore_case"),
                                  group.get("ignore_words", []), group.get("same_any", []))
        return found
    keys = pd.DataFrame({c: comparison_key(df[c], present[c].get("compare", "ignore_case")) for c in cols}, index=df.index)
    keys = keys[(keys != "").all(axis=1)]
    same = defaultdict(list)
    for row, key in zip(keys.index, keys.itertuples(index=False, name=None)):
        same[key].append(row)
    return [rows for rows in same.values() if len(rows) > 1]


def _norm(text):
    """Values that differ only by capitals, punctuation, a middle initial or a title count as the same."""
    words = words_only(text.casefold()).split()
    # Only a single LETTER is an initial: the 1 in "House 1" is a real difference.
    return " ".join(w for w in words if w not in TITLES and (len(w) > 1 or not w.isalpha() or len(words) == 1))


def _merge_wins_mode(column, settings):
    """Return 'yes', 'no' or 'off' for a column (explicit setting or name default)."""
    spec = settings.get("columns", {}).get(column, {})
    if spec.get("merge_wins") is not None:
        return spec["merge_wins"]
    # The settings name and the aliases (other headers of the same column) all count.
    names = [re.sub(r"[\W_]+", "_", str(n).casefold()) for n in (column, *spec.get("aliases", []))]
    if any(term in name for name in names for term in BLOCK_TERMS):
        return "yes"
    if any(term in name for name in names for term in CONSENT_TERMS):
        return "no"
    return "off"


def _classify_flag(value, mode):
    """Return 'win', 'lose', 'empty' or 'unclear' for a value in a merge_wins column."""
    cleaned = value.strip().casefold()
    if cleaned == "":
        return "empty"
    if mode == "yes":
        return "win" if cleaned in BLOCKED else "lose" if cleaned in NOT_BLOCKED else "unclear"
    return "win" if cleaned in REFUSED else "lose" if cleaned in CONSENTED else "unclear"


def merge_duplicate_rows(cleaned, original, changes, settings):
    """Returns (cleaned, changes, merged_away, conflicts).
    merged_away: {row: reason} for the rows that were folded into another row (they go to the rejected file).
    conflicts: {row: reason} for the surviving rows whose merged rows disagreed about a value (they go to review)."""
    groups = [g for g in settings.get("duplicate_groups", []) if g.get("action") == "merge"]
    present = {c: s for c, s in settings["columns"].items() if c in cleaned.columns}
    groups = [g for g in groups if all(c in present for c in g["columns"] + g.get("same", []) + g.get("same_any", []))]
    if not groups:
        return cleaned, changes, {}, {}
    cleaned = cleaned.copy()
    cleaned[MERGED_FROM] = ""
    data_columns = [c for c in cleaned.columns if not c.startswith("_")]
    win_modes = {c: _merge_wins_mode(c, settings) for c in data_columns}
    order = {row: i for i, row in enumerate(cleaned.index)}
    # Read and write plain arrays: single-cell access on a big table is very slow.
    # Edited columns are put back into the table once per group, so the next group sees them.
    data = {c: cleaned[c].to_numpy(dtype=object, copy=True) for c in [*data_columns, MERGED_FROM]}
    merged_away, conflicts, updates = {}, {}, []
    for group in groups:
        active = cleaned.drop(index=list(merged_away))
        match_columns = (set(group["columns"]) | set(group.get("same", [])) | set(group.get("same_any", []))
                         | set(group.get("ignore_columns", [])))
        match_columns |= {c for c in data_columns if c == "id" or c.endswith("_id")}  # identifiers differ by nature
        touched = {MERGED_FROM}
        for rows in _clusters(active, group, present):
            rows = sorted(rows, key=order.get)
            filled = {r: sum(1 for c in data_columns if data[c][order[r]] != "") for r in rows}
            how = group.get("survivor", "most_complete")
            survivor = (rows[0] if how == "first" else rows[-1] if how == "last"
                        else max(rows, key=lambda r: (filled[r], -order[r])))
            others = sorted((r for r in rows if r != survivor), key=lambda r: (-filled[r], order[r]))
            clash, unclear = [], []
            for column in data_columns:
                mode = win_modes[column]
                mine = data[column][order[survivor]]
                if mode != "off":
                    mine_kind = _classify_flag(mine, mode)
                    if mine_kind == "unclear":
                        unclear.append(f"{column}: unclear value '{mine}' (row {survivor})")
                    winner_val, winner_row = (mine, survivor) if mine_kind == "win" else (None, None)
                    for other in others:
                        theirs = data[column][order[other]]
                        if theirs.strip() == "":
                            continue
                        their_kind = _classify_flag(theirs, mode)
                        if their_kind == "unclear":
                            unclear.append(f"{column}: unclear value '{theirs}' (row {other})")
                        if their_kind == "win" and winner_val is None:
                            winner_val, winner_row = theirs, other
                    if winner_val is not None:
                        if mine_kind != "win":
                            data[column][order[survivor]] = winner_val
                            touched.add(column)
                            updates.append((survivor, column, winner_val,
                                            f"kept from the duplicate on row {winner_row}: {column} must not be lost"))
                        continue
                for other in others:
                    theirs = data[column][order[other]]
                    if theirs == "":
                        continue
                    if mine == "":
                        data[column][order[survivor]] = mine = theirs
                        touched.add(column)
                        updates.append((survivor, column, theirs, f"filled from the duplicate on row {other}"))
                    elif _norm(mine) != _norm(theirs) and column not in match_columns:
                        if mode == "off" or (_classify_flag(mine, mode) != "unclear"
                                             and _classify_flag(theirs, mode) != "unclear"):
                            clash.append(f"{column}: '{mine}' vs '{theirs}' (row {other})")
            label = ", ".join(map(str, others))
            # A disagreement found earlier moves along when its row is folded into this one.
            earlier = [conflicts.pop(r) for r in [survivor, *others] if r in conflicts]
            merged = data[MERGED_FROM]
            merged[order[survivor]] = (merged[order[survivor]] + ", " if merged[order[survivor]] else "") + label
            for other in others:
                merged_away[other] = f"Merged into row {survivor} (same {' + '.join(group['columns'])})"
                if merged[order[other]]:  # that row had absorbed others earlier
                    merged[order[survivor]] += ", " + merged[order[other]]
            if unclear or (clash and group.get("on_conflict", "review") == "review"):
                shown = unclear + clash if group.get("on_conflict", "review") == "review" else unclear
                earlier.append(f"Merged rows {label}; the values differ: " + "; ".join(shown[:4]))
            if earlier:
                conflicts[survivor] = "; ".join(earlier)
        for column in touched:
            cleaned[column] = data[column]
    return cleaned, merge_changes(changes, updates, original), merged_away, conflicts


def review_lost_refusals(table, rejects, reviews, settings):
    """A row rejected as a duplicate may hold a refusal that the first row lacks: a person must look."""
    modes = {c: _merge_wins_mode(c, settings) for c in table.columns if not c.startswith("_")}
    for row, reasons in list(rejects.items()):
        for first in {int(n) for r in reasons for n in re.findall(r"uplicate.*, first seen on row (\d+)", r)}:
            for column, mode in modes.items():
                if mode == "off":
                    continue
                theirs, mine = table.at[row, column], table.at[first, column]
                if (_classify_flag(theirs, mode) in ("win", "unclear") and _classify_flag(mine, mode) != "win"
                        and theirs.strip().casefold() != mine.strip().casefold()):
                    reviews[first].append(f"The rejected duplicate on row {row} has a different {column} - "
                                          "it may be a refusal")
