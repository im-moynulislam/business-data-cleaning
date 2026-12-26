"""Reading CSV and Excel files into a table of text."""

import csv
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from cleaner.errors import CleanerError


def normalize_header(name):
    return str(name).strip().lower().replace(" ", "_")


def read_csv_rows(path):
    """Return [(line number in the file, [values])], skipping blank lines."""
    for encoding in ("utf-8-sig", "cp1252"):
        rows = []
        try:
            with open(path, newline="", encoding=encoding) as f:
                reader = csv.reader(f, strict=True)
                start = 1
                for values in reader:
                    # Only truly blank lines are skipped. A row like ",,," is real and gets checked.
                    if len(values) > 1 or (values and values[0].strip()):
                        rows.append((start, values))
                    start = reader.line_num + 1
            if encoding != "utf-8-sig":
                print("Note: the file is not UTF-8. Read it as Windows-1252; check special characters.")
            return rows
        except UnicodeDecodeError:
            continue
        except csv.Error as error:
            raise CleanerError(f"The CSV is broken near line {reader.line_num}: {error}")
    raise CleanerError("The file could not be read as text (unknown encoding).")


def cell_to_text(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        if value.time() == datetime.min.time():
            return value.date().isoformat()
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def read_excel_rows(path, sheet):
    try:
        book = load_workbook(path, data_only=True)
    except Exception as error:
        raise CleanerError(f"Could not open the Excel file ({error}).")
    if sheet and sheet not in book.sheetnames:
        raise CleanerError(f"There is no sheet called '{sheet}'. Sheets: {book.sheetnames}")
    ws = book[sheet] if sheet else book.worksheets[0]
    if not sheet and len(book.worksheets) > 1:
        print(f"Note: the file has several sheets. Using '{ws.title}'. Use --sheet to pick another.")
    rows = []
    for number, cells in enumerate(ws.iter_rows(min_row=1, min_col=1, values_only=True), start=1):
        values = [cell_to_text(v) for v in cells]
        if any(v.strip() for v in values):
            rows.append((number, values))
    if rows:  # drop columns that are completely empty, header included
        width = max(len(v) for _, v in rows)
        rows = [(n, v + [""] * (width - len(v))) for n, v in rows]
        keep = [i for i in range(width) if any(v[i].strip() for _, v in rows)]
        rows = [(n, [v[i] for i in keep]) for n, v in rows]
    return rows


def read_table(path, sheet=None):
    """Read a CSV or Excel file as text. The index of the result is the row
    number in the original file, so reports point to the right place."""
    path = Path(path)
    if not path.is_file():
        raise CleanerError(f"Could not find '{path}'.")
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        rows = read_excel_rows(path, sheet)
    elif suffix == ".xls":
        raise CleanerError("This is an old .xls file. Open it in Excel, save it as .xlsx, and try again.")
    else:
        rows = read_csv_rows(path)

    if not rows:
        raise CleanerError(f"'{path.name}' is empty.")
    header = [h.strip() for h in rows[0][1]]
    data = rows[1:]
    if not data:
        raise CleanerError(f"'{path.name}' has headers but no records.")
    if "" in header:
        raise CleanerError(f"Column number {header.index('') + 1} has no name in the header row. "
                           "Give it a name (or remove the extra comma) and try again.")
    seen = [normalize_header(h) for h in header]
    repeated = sorted({h for h in seen if seen.count(h) > 1})
    if repeated:
        raise CleanerError(f"These column names appear more than once: {repeated}. Rename one and try again.")
    wrong = [(n, len(v)) for n, v in data if len(v) != len(header)]
    if wrong:
        examples = "\n".join(f"  line {n}: {count} values" for n, count in wrong[:5])
        raise CleanerError(
            f"{len(wrong)} row(s) do not have the same number of values as the header "
            f"({len(header)} columns):\n{examples}\n"
            "Cleaning them would put data in the wrong columns, so nothing was done. "
            "Look for an extra or missing comma on those lines.")

    return pd.DataFrame([v for _, v in data], columns=header,
                        index=[n for n, _ in data], dtype=object)
