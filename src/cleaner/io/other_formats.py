"""Readers for .xls, .xlsb, .ods, .zip and password-protected Excel files.

Passwords come only from ROWMEND_FILE_PASSWORD; decrypted bytes stay in memory.
Zip archives extract a single table to a temp folder that is always deleted.
"""

from contextlib import contextmanager
import io
import os
from pathlib import Path, PurePosixPath
import tempfile
import zipfile

from cleaner.errors import CleanerError
from cleaner.io.limits import OLE_MAGIC, PASSWORD_MSG, check_zip_limits

PASSWORD_ENV = "ROWMEND_FILE_PASSWORD"
CALAMINE_SUFFIXES = (".xls", ".xlsb", ".ods")
ZIP_SUFFIXES = (".zip",)
READABLE_IN_ZIP = (".csv", ".tsv", ".txt", ".xlsx", ".xlsm", ".xls", ".xlsb", ".ods", ".json", ".jsonl", ".ndjson", ".db", ".sqlite", ".sqlite3")


def _is_ole_file(path):
    try:
        with Path(path).open("rb") as fh:
            return fh.read(len(OLE_MAGIC)) == OLE_MAGIC
    except OSError as error:
        raise CleanerError(f"Could not open the Excel file ({error}).")


def decrypt_office_bytes(path, must_check_encrypted=False):
    """Decrypt an encrypted OLE2 Excel file into BytesIO via ROWMEND_FILE_PASSWORD."""
    path = Path(path)
    if not _is_ole_file(path):
        return None
    password = os.environ.get(PASSWORD_ENV, "")
    if not password and not must_check_encrypted:
        raise CleanerError(PASSWORD_MSG)
    try:
        import msoffcrypto
    except ImportError:
        if must_check_encrypted and not password:
            return None
        raise CleanerError("Reading password-protected Excel files needs msoffcrypto-tool. Run: pip install msoffcrypto-tool")
    try:
        with path.open("rb") as fh:
            office = msoffcrypto.OfficeFile(fh)
            if not office.is_encrypted():
                return None
            if not password:
                raise CleanerError(PASSWORD_MSG)
            buf = io.BytesIO()
            try:
                office.load_key(password=password)
                office.decrypt(buf)
            except Exception:
                raise CleanerError(f"Could not unlock the Excel file. Check {PASSWORD_ENV} and try again.")
    except CleanerError:
        raise
    except Exception as error:
        raise CleanerError(f"Could not open the Excel file ({error}).")
    buf.seek(0)
    return buf


def _open_calamine(path, suffix):
    """Open .xls/.xlsb/.ods via python-calamine, decrypting .xls in memory if needed."""
    try:
        from python_calamine import CalamineWorkbook
    except ImportError:
        raise CleanerError("Reading .xls, .xlsb and .ods files needs python-calamine. Run: pip install python-calamine")
    if suffix == ".xls":
        buf = decrypt_office_bytes(path, must_check_encrypted=True)
        if buf is not None:
            try:
                return CalamineWorkbook.from_filelike(buf)
            except Exception as error:
                raise CleanerError(f"Could not open the decrypted Excel file ({error}).")
    try:
        return CalamineWorkbook.from_path(str(path))
    except Exception as error:
        raise CleanerError(f"Could not open the spreadsheet file ({error}).")


def _get_sheet(book, name, suffix, fill_merged):
    """Fetch a calamine sheet and its merged ranges (ODS has no merged-range API)."""
    want_merged = bool(fill_merged) and suffix != ".ods"
    try:
        sheet = book.get_sheet_by_name(name, load_merged_cells=want_merged)
    except TypeError:
        sheet = book.get_sheet_by_name(name)
    try:
        return sheet, list(sheet.merged_cell_ranges or []) if want_merged else []
    except Exception:
        return sheet, []


def _calamine_sheet_rows(sheet, ranges, fill_merged, cell_to_text):
    """Convert a calamine sheet to [(1-based row number, [text values])]."""
    grid = [list(r) for r in sheet.to_python(skip_empty_area=False)]
    if fill_merged and ranges:
        for item in ranges:
            (r1, c1), (r2, c2) = item if (len(item) == 2 and isinstance(item[0], (tuple, list))) else (item[:2], item[2:])
            if r1 >= len(grid) or c1 >= len(grid[r1]) or grid[r1][c1] in (None, ""):
                continue
            value = grid[r1][c1]
            for r in range(r1, min(r2 + 1, len(grid))):
                for c in range(c1, min(c2 + 1, len(grid[r]))):
                    grid[r][c] = value
    rows = [(n, [cell_to_text(c) for c in cells]) for n, cells in enumerate(grid, start=1)]
    rows = [(n, v) for n, v in rows if any(x.strip() for x in v)]
    if rows:  # drop columns that are completely empty, header included
        width = max(len(v) for _, v in rows)
        rows = [(n, v + [""] * (width - len(v))) for n, v in rows]
        keep = [i for i in range(width) if any(v[i].strip() for _, v in rows)]
        rows = [(n, [v[i] for i in keep]) for n, v in rows]
    return rows


def read_calamine_rows(path, sheet, options, notes, add_note, cell_to_text):
    """Read one sheet from a .xls, .xlsb or .ods file."""
    suffix = Path(path).suffix.lower()
    book = _open_calamine(path, suffix)
    names = list(book.sheet_names)
    if sheet and sheet not in names:
        raise CleanerError(f"There is no sheet called '{sheet}'. Sheets: {names}")
    chosen = sheet or names[0]
    if not sheet and len(names) > 1:
        add_note(notes, f"The file has several sheets. Using '{chosen}'. Use --sheet to pick another, or --sheet all to read them all.")
    fill_merged = options.get("fill_merged", True)
    ws, ranges = _get_sheet(book, chosen, suffix, fill_merged)
    if suffix == ".ods":
        add_note(notes, "Merged cell ranges cannot be detected in .ods files; only the top-left cell keeps its value.")
    elif ranges and fill_merged:
        add_note(notes, "Merged cells were found. Their value was copied into every cell they cover.")
    return _calamine_sheet_rows(ws, ranges, fill_merged, cell_to_text)


def read_calamine_all_sheets(path, options, notes, add_note, cell_to_text, table_from_rows, pd):
    """Read and stack every non-empty sheet of a .xls, .xlsb or .ods file."""
    suffix = Path(path).suffix.lower()
    book = _open_calamine(path, suffix)
    fill_merged = options.get("fill_merged", True)
    pieces = []
    for name in book.sheet_names:
        ws, ranges = _get_sheet(book, name, suffix, fill_merged)
        rows = _calamine_sheet_rows(ws, ranges, fill_merged, cell_to_text)
        if len(rows) < 2:
            add_note(notes, f"Sheet '{name}' has no records and was skipped.")
            continue
        piece = table_from_rows(rows, name, options, notes)
        piece["_sheet"], piece["_sheet_row"] = name, piece.index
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


@contextmanager
def extract_single_zip_file(zip_path):
    """Extract the single readable table file from a .zip into a deleted temp folder."""
    try:
        with zipfile.ZipFile(Path(zip_path), "r") as zf:
            check_zip_limits(zf, label="This zip file", password_msg="This zip file is password protected. Extract it first and try again.")
            chosen = []
            for info in zf.infolist():
                norm = info.filename.replace("\\", "/")
                parts = PurePosixPath(norm).parts
                if norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":") or ".." in parts:
                    raise CleanerError("This zip file contains an unsafe path and was refused.")
                if info.is_dir() or "__MACOSX" in parts or any(p.startswith(".") for p in parts if p not in ("", ".")):
                    continue
                ext = PurePosixPath(norm).suffix.lower()
                if ext == ".zip":
                    raise CleanerError("Nested zip files are not allowed. Extract the inner file first.")
                if ext not in READABLE_IN_ZIP:
                    raise CleanerError(f"This zip file contains an unsupported file ('{PurePosixPath(norm).name}').")
                chosen.append((info, PurePosixPath(norm).name))
            if len(chosen) != 1:
                raise CleanerError(f"This zip file must hold exactly one readable table file (found {len(chosen)}).")
            info, out_name = chosen[0]
            with tempfile.TemporaryDirectory() as tmpdir:
                target = Path(tmpdir) / out_name
                with zf.open(info, "r") as src, target.open("wb") as dst:
                    while chunk := src.read(65536):
                        dst.write(chunk)
                yield target
    except CleanerError:
        raise
    except (zipfile.BadZipFile, OSError):
        raise CleanerError("This file is not a valid zip archive.")
