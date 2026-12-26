"""Keeps the change log: one record per cell that was changed."""


import pandas as pd

from cleaner.constants import CHANGE_COLUMNS
from cleaner.io.readers import normalize_header


def merge_changes(changes, updates, original):
    """Add later corrections to the change log. updates: [(row, column, new value, what)].
    A cell keeps ONE record: its original value and its final value."""
    if not updates:
        return changes
    changes = changes.copy()
    id_column = next((c for c in original.columns if normalize_header(c).endswith("_id")), None)
    where = {(r, c): i for i, (r, c) in enumerate(zip(changes["source_row"], changes["column"]))}
    new_records = []
    for row, column, value, what in updates:
        i = where.get((row, column))
        if i is not None:
            changes.iat[i, CHANGE_COLUMNS.index("new_value")] = value
            changes.iat[i, CHANGE_COLUMNS.index("action")] = f"{changes.iat[i, CHANGE_COLUMNS.index('action')]}; {what}"
        else:
            record_id = original.at[row, id_column].strip() if id_column else ""
            new_records.append([row, record_id, column, original.at[row, column], value, what])
    if new_records:
        changes = pd.concat([changes, pd.DataFrame(new_records, columns=CHANGE_COLUMNS)], ignore_index=True)
    return changes
