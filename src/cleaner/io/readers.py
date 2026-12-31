"""Reading CSV, text, Excel, JSON and SQLite files into a table of text.

Every reader returns rows as [(row number in the file, [values])], so the
reports can point to the right place in the original file."""

import csv
import io
import json
import math
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from cleaner.errors import CleanerError
import zipfile

from cleaner.io.limits import check_excel_zip, check_file_size, check_text_file, check_zip_limits
from cleaner.io.other_formats import (CALAMINE_SUFFIXES, ZIP_SUFFIXES, decrypt_office_bytes, extract_single_zip_file,
                                      read_calamine_all_sheets, read_calamine_rows)
from cleaner.io.sniff import DELIMITER_NAMES, decode_bytes, sniff_delimiter

EXCEL_SUFFIXES = (".xlsx", ".xlsm")
JSON_SUFFIXES = (".json", ".jsonl", ".ndjson")
SQLITE_SUFFIXES = (".db", ".sqlite", ".sqlite3")
TOTAL_ROW = re.compile(r"^\s*(grand\s+|sub\s*-?\s*)?total\b|^\s*(sum|average|মোট)\s*:?\s*$", re.I)
GARBLED = re.compile("[ÃÂàâ][\u0080-\u00bf\u2018-\u203a\u20ac\u2122\u0192\u02c6\u02dc\u0160\u0161\u0152\u0153\u017d\u017e\u0178]")


def normalize_header(name):
    return str(name).strip().lower().replace(" ", "_")


def cell_to_text(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        if value.time() == datetime.min.time():
            return value.date().isoformat()
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        if value.is_integer():
            return str(int(value))
    return str(value)


def add_note(notes, text):
    if notes is not None and text not in notes:
        notes.append(text)


# ---------------------------------------------------------------- text files

def _first_lines(text, count=60):
    """A start of the text that holds its first `count` lines whole, which is all
    sniff_delimiter looks at. Given everything, it would copy the whole file."""
    size = 65536
    while size < len(text) and len(text[:size].splitlines()) <= count:
        size *= 2
    return text[:size]


def read_csv_rows(path, options=None, notes=None):
    """Return [(line number in the file, [values])], skipping blank lines.
    The encoding (UTF-8, UTF-16, Windows-1252 ...) and the separator (, ; tab |) are detected."""
    options = options or {}
    path = Path(path)
    text, encoding, note = decode_bytes(path.read_bytes(), options.get("encoding", "auto"))
    if note:
        add_note(notes, note)
    delimiter = sniff_delimiter(_first_lines(text), options.get("delimiter", "auto"), path.suffix.lower())
    if delimiter != ",":
        add_note(notes, f"The columns are separated by a {DELIMITER_NAMES.get(delimiter, delimiter)}, not a comma. Read correctly.")
    # Read from UTF-8 bytes: io.StringIO would hold a copy with 4 bytes per character.
    # "surrogatepass" keeps the lone surrogates that a chosen encoding (e.g. UTF-7) can produce.
    data = text.encode("utf-8", "surrogatepass")
    del text
    stream = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", errors="surrogatepass", newline="")
    del data
    rows = []
    seen = {}  # each repeated cell value is stored once
    reader = csv.reader(stream, delimiter=delimiter, strict=True)
    try:
        start = 1
        for values in reader:
            # Only truly blank lines are skipped. A row like ",,," is real and gets checked.
            if len(values) > 1 or (values and values[0].strip()):
                rows.append((start, [seen.setdefault(value, value) for value in values]))
            start = reader.line_num + 1
    except csv.Error as error:
        if "field larger than field limit" in str(error).lower():
            raise CleanerError(
                f"The CSV is broken near line {reader.line_num}: a cell is longer than {csv.field_size_limit()} characters."
            )
        raise CleanerError(f"The CSV is broken near line {reader.line_num}: {error}")
    return rows


# --------------------------------------------------------------------- Excel

def _open_book(path):
    buf = decrypt_office_bytes(path)
    if buf is not None:
        try:
            with zipfile.ZipFile(buf, "r") as zf:
                check_zip_limits(zf)
        except (zipfile.BadZipFile, OSError):
            raise CleanerError("The decrypted Excel file is not a valid zip archive (.xlsx/.xlsm).")
        buf.seek(0)
        try:
            return load_workbook(buf, data_only=True)
        except Exception as error:
            raise CleanerError(f"Could not open the decrypted Excel file ({error}).")
    check_excel_zip(path)
    try:
        return load_workbook(path, data_only=True)
    except Exception as error:
        raise CleanerError(f"Could not open the Excel file ({error}).")


ZERO_FORMAT = re.compile(r"0{2,}")


def _shown_value(cell):
    """A whole number formatted 00000 is shown by Excel with its leading zeros (ZIP codes, phones)."""
    value = cell.value
    if (isinstance(value, (int, float)) and not isinstance(value, bool) and ZERO_FORMAT.fullmatch(cell.number_format)
            and value >= 0 and value == int(value)):
        return str(int(value)).zfill(len(cell.number_format))
    return value


def _sheet_rows(ws, fill_merged=True):
    grid = [[_shown_value(cell) for cell in cells] for cells in ws.iter_rows(min_row=1, min_col=1)]
    if fill_merged:
        for merged in ws.merged_cells.ranges:
            value = _shown_value(ws.cell(merged.min_row, merged.min_col))
            if value is None:
                continue
            for r in range(merged.min_row, merged.max_row + 1):
                for c in range(merged.min_col, merged.max_col + 1):
                    if r - 1 < len(grid) and c - 1 < len(grid[r - 1]):
                        grid[r - 1][c - 1] = value
    rows = []
    for number, cells in enumerate(grid, start=1):
        values = [cell_to_text(v) for v in cells]
        if any(v.strip() for v in values):
            rows.append((number, values))
    if rows:  # drop columns that are completely empty, header included
        width = max(len(v) for _, v in rows)
        rows = [(n, v + [""] * (width - len(v))) for n, v in rows]
        keep = [i for i in range(width) if any(v[i].strip() for _, v in rows)]
        rows = [(n, [v[i] for i in keep]) for n, v in rows]
    return rows


def _warn_uncalculated_formulas(path, title, notes):
    """A file written by a script has formulas without results; Excel would calculate them, we cannot."""
    if Path(path).stat().st_size > 20_000_000:
        return
    try:
        formulas = load_workbook(path, data_only=False)[title]
        values = load_workbook(path, data_only=True)[title]
    except Exception:
        return
    empty = 0
    for row_f, row_v in zip(formulas.iter_rows(), values.iter_rows()):
        for cell_f, cell_v in zip(row_f, row_v):
            if isinstance(cell_f.value, str) and cell_f.value.startswith("=") and cell_v.value is None:
                empty += 1
    if empty:
        add_note(notes, f"{empty} cell(s) hold a formula that has no saved result (the file was never opened and saved in Excel). "
                        "They were read as empty. Open the file in Excel, save it, and run again.")


def read_excel_rows(path, sheet, options=None, notes=None):
    options = options or {}
    book = _open_book(path)
    if sheet and sheet not in book.sheetnames:
        raise CleanerError(f"There is no sheet called '{sheet}'. Sheets: {book.sheetnames}")
    ws = book[sheet] if sheet else book.worksheets[0]
    if not sheet and len(book.worksheets) > 1:
        add_note(notes, f"The file has several sheets. Using '{ws.title}'. Use --sheet to pick another, or --sheet all to read them all.")
    _warn_uncalculated_formulas(path, ws.title, notes)
    merged = bool(ws.merged_cells.ranges)
    if merged and options.get("fill_merged", True):
        add_note(notes, "Merged cells were found. Their value was copied into every cell they cover.")
    return _sheet_rows(ws, options.get("fill_merged", True))


# ---------------------------------------------------------------- JSON, SQLite

def _flat(value, prefix, out):
    if isinstance(value, dict):
        for key, inner in value.items():
            _flat(inner, f"{prefix}.{key}" if prefix else str(key), out)
    elif isinstance(value, list):
        out[prefix] = json.dumps(value, ensure_ascii=False)
    else:
        out[prefix] = cell_to_text(value)


def read_json_rows(path, options=None, notes=None):
    text, _, note = decode_bytes(Path(path).read_bytes(), (options or {}).get("encoding", "auto"))
    if note:
        add_note(notes, note)
    text = text.lstrip("\ufeff")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = []
        for number, line in enumerate(text.splitlines(), start=1):
            if line.strip():
                try:
                    data.append(json.loads(line))
                except json.JSONDecodeError as error:
                    raise CleanerError(f"The JSON file is broken near line {number}: {error}")
    if isinstance(data, dict):
        lists = [v for v in data.values() if isinstance(v, list) and v and all(isinstance(i, dict) for i in v)]
        if len(lists) != 1:
            raise CleanerError("The JSON file must hold a list of records, e.g. [{\"name\": \"Rahim\"}, ...].")
        data = lists[0]
    if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
        raise CleanerError("The JSON file must hold a list of records, e.g. [{\"name\": \"Rahim\"}, ...].")
    flat = []
    for item in data:
        out = {}
        _flat(item, "", out)
        flat.append(out)
    header = []
    for item in flat:
        header += [k for k in item if k not in header]
    if not header:
        return []
    rows = [(1, header)] + [(i + 2, [item.get(k, "") for k in header]) for i, item in enumerate(flat)]
    return rows


def sqlite_tables(path):
    try:
        con = sqlite3.connect(f"file:{Path(path).resolve().as_posix()}?mode=ro", uri=True)
        try:
            return [r[0] for r in con.execute(
                "select name from sqlite_master where type in ('table','view') and name not like 'sqlite_%' order by name")]
        finally:
            con.close()
    except sqlite3.Error as error:
        raise CleanerError(f"Could not open the database ({error}).")


def read_sqlite_rows(path, table, notes=None):
    names = sqlite_tables(path)
    if not names:
        raise CleanerError("The database has no tables.")
    if not table:
        if len(names) > 1:
            raise CleanerError(f"The database has several tables: {names}. Say which one with --sheet <table>.")
        table = names[0]
    if table not in names:
        raise CleanerError(f"There is no table called '{table}'. Tables: {names}")
    con = sqlite3.connect(f"file:{Path(path).resolve().as_posix()}?mode=ro", uri=True)
    try:
        cur = con.execute('select * from "%s"' % table.replace('"', '""'))
        header = [d[0] for d in cur.description]
        rows = [(1, header)]
        for i, values in enumerate(cur, start=2):
            rows.append((i, ["<binary>" if isinstance(v, bytes) else cell_to_text(v) for v in values]))
    except sqlite3.Error as error:
        raise CleanerError(f"Could not read the table ({error}).")
    finally:
        con.close()
    add_note(notes, f"Read the table '{table}' of the database.")
    return rows


# ------------------------------------------------------------ header and rows

def _is_number(text):
    try:
        float(text.replace(",", ""))
        return True
    except ValueError:
        return False


def find_header(rows, header_row="auto"):
    """The position in rows of the header row. "auto" skips title lines above the table."""
    if header_row in (None, 1):
        return 0
    if isinstance(header_row, int):
        for position, (number, _) in enumerate(rows):
            if number == header_row:
                return position
            if number > header_row:
                return position
        return 0
    sample = rows[:40]
    filled = [sum(1 for v in values if v.strip()) for _, values in sample]
    widest = max(filled)
    need = max(2, math.ceil(0.6 * widest))
    for position, (_, values) in enumerate(sample[:-1]):
        cells = [v.strip() for v in values if v.strip()]
        if len(cells) > 1 and len(set(cells)) == 1:  # a merged title row, copied into every column
            continue
        if len(cells) >= need and sum(not _is_number(c) for c in cells) >= 0.7 * len(cells):
            return position
    return 0


def combine_headers(rows, position, count):
    """Two or three header lines (a group name above a column name) become one name."""
    parts = []
    for _, values in rows[position:position + count]:
        carried, filled = "", []
        for value in values:
            carried = value.strip() or carried
            filled.append(carried)
        parts.append(filled)
    combined = []
    for column in zip(*parts):
        seen = []
        for part in column:
            if part and part not in seen:
                seen.append(part)
        combined.append(" ".join(seen))
    return combined


def repair_mojibake(text):
    """Text that was UTF-8 but read as Windows-1252 (Ã© for é, à¦¬ for ব) is put right."""
    if not GARBLED.search(text):
        return text
    try:
        raw = bytes(ord(c.encode("cp1252").decode("latin-1")) if c.encode("cp1252", "ignore") else ord(c) for c in text)
        return raw.decode("utf-8")
    except (UnicodeDecodeError, ValueError):
        return text


def _title_hint(position, options):
    if position or options.get("header_row") == "auto":
        return ""
    return ('\nIf the file has title lines above the column names, use --header-row auto '
            '(or "read": {"header_row": "auto"} in the settings).')


def table_from_rows(rows, name, options=None, notes=None):
    """Header checks and the DataFrame. The index is the row number in the file."""
    options = options or {}
    if not rows:
        raise CleanerError(f"'{name}' is empty.")
    position = find_header(rows, options.get("header_row"))
    count = int(options.get("header_rows", 1))
    if position:
        skipped = [" ".join(v for v in values if v.strip())[:60] for _, values in rows[:position]]
        add_note(notes, f"Skipped {position} line(s) above the header (file rows {rows[0][0]}-{rows[position - 1][0]}): "
                        + "; ".join(skipped[:3]) + (" ..." if len(skipped) > 3 else ""))
    header = combine_headers(rows, position, count) if count > 1 else [h.strip() for h in rows[position][1]]
    data = rows[position + count:]
    if not data:
        raise CleanerError(f"'{name}' has headers but no records.")
    if options.get("drop_total_rows"):
        kept = []
        for number, values in data:
            first = next((v for v in values if v.strip()), "")
            if TOTAL_ROW.match(first) and sum(1 for v in values if v.strip()) <= max(2, len(values) // 2 + 1):
                add_note(notes, f"Removed the total row at file row {number} ('{first.strip()[:30]}').")
            else:
                kept.append((number, values))
        data = kept
        if not data:
            raise CleanerError(f"'{name}' has headers but no records.")
    if "" in header:
        raise CleanerError(f"Column number {header.index('') + 1} has no name in the header row. "
                           "Give it a name (or remove the extra comma) and try again." + _title_hint(position, options))
    seen = [normalize_header(h) for h in header]
    repeated = sorted({h for h in seen if seen.count(h) > 1})
    if repeated:
        raise CleanerError(f"These column names appear more than once: {repeated}. Rename one and try again."
                           + _title_hint(position, options))
    wrong = [(n, len(v)) for n, v in data if len(v) != len(header)]
    if wrong:
        examples = "\n".join(f"  line {n}: {count} values" for n, count in wrong[:5])
        hint = _title_hint(position, options)
        raise CleanerError(
            f"{len(wrong)} row(s) do not have the same number of values as the header "
            f"({len(header)} columns):\n{examples}\n"
            "Cleaning them would put data in the wrong columns, so nothing was done. "
            "Look for an extra or missing comma on those lines." + hint)

    values = [v for _, v in data]
    garbled = sum(1 for row in values for cell in row if GARBLED.search(cell))
    if garbled:
        if options.get("fix_mojibake"):
            values = [[repair_mojibake(cell) for cell in row] for row in values]
            add_note(notes, f"{garbled} cell(s) with garbled characters (wrong encoding) were repaired.")
        else:
            add_note(notes, f"{garbled} cell(s) look like garbled text (for example Ã© or à¦¬). "
                            'Set "read": {"fix_mojibake": true} to repair them.')
    return pd.DataFrame(values, columns=header, index=[n for n, _ in data], dtype=object)


# ------------------------------------------------------------------ the entry

def _rows_for(path, sheet, options, notes):
    suffix = path.suffix.lower()
    if suffix in EXCEL_SUFFIXES:
        return read_excel_rows(path, sheet, options, notes)
    if suffix in CALAMINE_SUFFIXES:
        return read_calamine_rows(path, sheet, options, notes, add_note, cell_to_text)
    if suffix in JSON_SUFFIXES:
        return read_json_rows(path, options, notes)
    if suffix in SQLITE_SUFFIXES:
        return read_sqlite_rows(path, sheet, notes)
    if suffix == ".pdf":
        raise CleanerError("PDF files cannot be read yet. Export the table from the PDF to Excel or CSV first.")
    check_text_file(path, options.get("encoding", "auto"))
    return read_csv_rows(path, options, notes)


def read_all_sheets(path, options, notes):
    book = _open_book(path)
    pieces = []
    for ws in book.worksheets:
        rows = _sheet_rows(ws, options.get("fill_merged", True))
        if len(rows) < 2:
            add_note(notes, f"Sheet '{ws.title}' has no records and was skipped.")
            continue
        piece = table_from_rows(rows, ws.title, options, notes)
        piece["_sheet"] = ws.title
        piece["_sheet_row"] = piece.index
        pieces.append(piece)
    if not pieces:
        raise CleanerError(f"'{Path(path).name}' is empty.")
    first = [c for c in pieces[0].columns if not c.startswith("_sheet")]
    table = pd.concat(pieces, ignore_index=True).fillna("")
    for piece in pieces[1:]:
        extra = [c for c in piece.columns if c not in first and not c.startswith("_sheet")]
        if extra:
            add_note(notes, f"Sheet '{piece['_sheet'].iloc[0]}' has extra columns: {extra}. They were added; other sheets have them empty.")
    table.index = range(2, len(table) + 2)
    add_note(notes, f"All {len(pieces)} sheets were read and stacked. Columns _sheet and _sheet_row say where each row came from; "
                    "the row numbers in the reports count from the top of the stacked table.")
    return table


def read_table(path, sheet=None, options=None):
    """Read a file as text. The index of the result is the row number in the
    original file, so reports point to the right place. Things worth telling the
    person (encoding, separator, skipped title lines) are in table.attrs["notes"]."""
    path = Path(path)
    options = dict(options or {})
    if not path.is_file():
        raise CleanerError(f"Could not find '{path}'.")
    check_file_size(path)
    if path.suffix.lower() in ZIP_SUFFIXES:
        with extract_single_zip_file(path) as inner:
            return read_table(inner, sheet=sheet, options=options)
    sheet = sheet or options.get("sheet")
    notes = []
    if path.suffix.lower() == ".xlsm":
        add_note(notes, "This is a macro-enabled workbook (.xlsm). Only data was read; macros were ignored.")
    if sheet == "all" and path.suffix.lower() in EXCEL_SUFFIXES:
        table = read_all_sheets(path, options, notes)
    elif sheet == "all" and path.suffix.lower() in CALAMINE_SUFFIXES:
        table = read_calamine_all_sheets(path, options, notes, add_note, cell_to_text, table_from_rows, pd)
    else:
        rows = _rows_for(path, sheet, options, notes)
        if not rows:
            raise CleanerError(f"'{path.name}' is empty.")
        table = table_from_rows(rows, path.name, options, notes)
    table.attrs["notes"] = notes
    return table
