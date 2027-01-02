"""Creating the run folder and the Excel report."""

import re
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import xlsxwriter
from xlsxwriter.exceptions import FileCreateError

EXCEL_MAX_ROWS = 1_048_576  # rows in one sheet, header and notices included
EXCEL_CHANGES_LIMIT = 100_000
CHUNK_ROWS = 10_000
_UNSAFE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def new_run_folder(output_folder, label):
    parent = Path(output_folder) / label
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    # Made before the loop: if a file is in the way, Windows raises FileExistsError
    # for it, which the loop would take for "this name is used" and never end.
    parent.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        folder = parent / (stamp if number == 1 else f"{stamp}_{number}")
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            number += 1


def _text(value):
    """Text as Excel can hold it: no illegal characters, plain newlines, at most 32,767 long."""
    return _UNSAFE.sub("", value).replace("\r\n", "\n").replace("\r", "\n")[:32767]


def _write_cell(sheet, row, col, value, formats):
    """Always a typed write_* call, so text can never turn into a formula or a link."""
    if not isinstance(value, str):
        if pd.api.types.is_scalar(value) and pd.isna(value):
            return
        if isinstance(value, (bool, np.bool_)):
            return sheet.write_boolean(row, col, bool(value))
        if isinstance(value, date):  # datetime is a kind of date
            return sheet.write_datetime(row, col, value, formats["datetime" if isinstance(value, datetime) else "date"])
        if isinstance(value, timedelta):
            return sheet.write_number(row, col, value.total_seconds() / 86400, formats["days"])
        if isinstance(value, (int, float, np.integer, np.floating)) and abs(value) != float("inf"):
            return sheet.write_number(row, col, value)
        value = str(value)  # includes inf and -inf, which Excel has no number for
    value = _text(value)
    if value:  # an empty string stays an empty cell
        sheet.write_string(row, col, value)


def _width(name, values):
    """Longest of the header and the first values (empty, NaN, 0 and False count as 0), plus 3."""
    shown = [_text(v) if isinstance(v, str) else "" if (pd.api.types.is_scalar(v) and pd.isna(v)) or not v else str(v)
             for v in values]
    return min(max(map(len, [str(name), *shown])) + 3, 60)


def _sheet_name(title, number, used):
    """At most 31 characters and unique (Excel ignores case). number > 1 marks a continuation."""
    while True:
        suffix = f" {number}" if number > 1 else ""
        name = title[: 31 - len(suffix)] + suffix
        if name.lower() not in used:
            used.add(name.lower())
            return name
        number += 1


def _write_sheet(sheet, table, banners, start, stop, formats):
    """Banner rows (note, notice) and a blank row, then the header and table rows start..stop."""
    header_row = len(banners) + 1 if banners else 0
    last = max(len(table.columns), 6) - 1
    for col, name in enumerate(table.columns):  # the only step that looks ahead: 499 rows
        sheet.set_column(col, col, _width(name, table.iloc[:499, col]))
    sheet.freeze_panes(header_row + 1, 0)
    for row, text in enumerate(banners):  # constant_memory: rows must be written top to bottom
        sheet.set_row(row, 45)
        sheet.merge_range(row, 0, row, last, "", formats["banner"])
        sheet.write_string(row, 0, _text(text), formats["banner"])
    for col, name in enumerate(table.columns):
        if formats["header"]:
            sheet.write_string(header_row, col, _text(str(name)), formats["header"])
        else:
            _write_cell(sheet, header_row, col, name, formats)
    row = header_row + 1
    for first in range(start, stop, CHUNK_ROWS):
        chunk = table.iloc[first : min(first + CHUNK_ROWS, stop)]
        for values in chunk.itertuples(index=False, name=None):
            for col, value in enumerate(values):
                _write_cell(sheet, row, col, value, formats)
            row += 1


def write_excel_report(path, sheets, note=None):
    """note: optional text shown in bold above the table on the first sheet.

    Streams row by row, so memory does not grow with the size of the tables.
    """
    options = {"constant_memory": True, "nan_inf_to_errors": False, "use_zip64": True}
    try:
        with xlsxwriter.Workbook(path, options) as book:
            formats = {
                "datetime": book.add_format({"num_format": "YYYY-MM-DD HH:MM:SS"}),
                "date": book.add_format({"num_format": "YYYY-MM-DD"}),
                "days": book.add_format({"num_format": "0"}),
                "banner": book.add_format({"bold": True, "bg_color": "#FFF2CC", "pattern": 1,
                                           "text_wrap": True, "valign": "vcenter"}),
                # pandas before 3.0 styled the header row; keep whatever this install did before
                "header": book.add_format({"bold": True, "border": 1, "align": "center", "valign": "top"})
                if int(pd.__version__.split(".")[0]) < 3 else None,
            }
            used = set()
            for position, (title, table) in enumerate(sheets.items()):
                banners = ["Important: " + note] if note and position == 0 else []
                total = len(table)
                if title == "Changes" and total > EXCEL_CHANGES_LIMIT:
                    banners.append(f"This sheet shows only the first {EXCEL_CHANGES_LIMIT:,} of {total:,} "
                                   "changes. The complete list is in the *_changes.csv file in the same folder.")
                    total = EXCEL_CHANGES_LIMIT
                per_sheet = EXCEL_MAX_ROWS - 1 - (len(banners) + 1 if banners else 0)
                for number, start in enumerate(range(0, max(total, 1), per_sheet), start=1):
                    sheet = book.add_worksheet(_sheet_name(title, number, used))
                    _write_sheet(sheet, table, banners, start, min(start + per_sheet, total), formats)
    except FileCreateError as error:  # callers handle PermissionError and OSError, as before
        raise error.args[0] from error
