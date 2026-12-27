"""Stacking several files (for example one per month or per branch) into one table."""

from pathlib import Path

import pandas as pd

from cleaner.errors import CleanerError
from cleaner.io.readers import normalize_header, read_table


def stack_tables(named_tables):
    """named_tables: [(file name, table)]. Columns are matched by their normalised names.
    Returns one table with columns _source_file and _file_row; the notes are in .attrs["notes"]."""
    if not named_tables:
        raise CleanerError("There is nothing to stack.")
    notes, names, pieces = [], {}, []
    for file_name, table in named_tables:
        notes += table.attrs.get("notes", [])
        renames = {}
        for column in table.columns:
            key = normalize_header(column)
            names.setdefault(key, column)
            renames[column] = names[key]
        piece = table.rename(columns=renames)
        piece = piece.assign(_source_file=file_name, _file_row=table.index)
        pieces.append(piece)
    union = list(names.values())
    for (file_name, _), piece in zip(named_tables, pieces):
        gone = [c for c in union if c not in piece.columns]
        if gone:
            notes.append(f"'{file_name}' has no column {gone}; those cells are empty for its rows.")
    result = pd.concat(pieces, ignore_index=True)
    result = result[union + ["_source_file", "_file_row"]].fillna("")
    result["_file_row"] = result["_file_row"].astype(str)
    result.index = range(2, len(result) + 2)
    notes.append(f"{len(named_tables)} files were stacked into one table. Columns _source_file and _file_row say where "
                 "each row came from; the row numbers in the reports count from the top of the stacked table.")
    result.attrs["notes"] = notes
    return result


def read_and_stack(paths, sheet=None, options=None):
    """Read every file and stack them. A single file is just read."""
    if len(paths) == 1:
        return read_table(paths[0], sheet, options)
    tables = []
    for path in paths:
        try:
            tables.append((Path(path).name, read_table(path, sheet, options)))
        except CleanerError as error:
            raise CleanerError(f"{Path(path).name}: {error}")
    return stack_tables(tables)
