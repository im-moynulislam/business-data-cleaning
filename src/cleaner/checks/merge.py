"""Merging rows that are the same person or company into one record (duplicate_groups with "action": "merge")."""

from collections import defaultdict

import pandas as pd

from cleaner.checks.fuzzy import similar_groups
from cleaner.checks.validate import comparison_key
from cleaner.rules.changes import merge_changes

MERGED_FROM = "_merged_from"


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


TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "sir", "md", "mx"}


def _norm(text):
    """Values that differ only by capitals, punctuation, a middle initial or a title count as the same."""
    words = "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in text.casefold()).split()
    return " ".join(w for w in words if w not in TITLES and (len(w) > 1 or len(words) == 1))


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
            clash = []
            for column in data_columns:
                mine = data[column][order[survivor]]
                for other in others:
                    theirs = data[column][order[other]]
                    if theirs == "":
                        continue
                    if mine == "":
                        data[column][order[survivor]] = mine = theirs
                        touched.add(column)
                        updates.append((survivor, column, theirs, f"filled from the duplicate on row {other}"))
                    elif _norm(mine) != _norm(theirs) and column not in match_columns:
                        clash.append(f"{column}: '{mine}' vs '{theirs}' (row {other})")
            label = ", ".join(map(str, others))
            merged = data[MERGED_FROM]
            merged[order[survivor]] = (merged[order[survivor]] + ", " if merged[order[survivor]] else "") + label
            for other in others:
                merged_away[other] = f"Merged into row {survivor} (same {' + '.join(group['columns'])})"
                if merged[order[other]]:  # that row had absorbed others earlier
                    merged[order[survivor]] += ", " + merged[order[other]]
            if clash and group.get("on_conflict", "review") == "review":
                conflicts[survivor] = f"Merged rows {label}; the values differ: " + "; ".join(clash[:4])
        for column in touched:
            cleaned[column] = data[column]
    return cleaned, merge_changes(changes, updates, original), merged_away, conflicts
