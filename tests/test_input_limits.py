"""Tests for input safety limits in cleaner.io.limits and cleaner.io.readers."""

import zipfile

import pytest
from openpyxl import Workbook

from cleaner.errors import CleanerError
from cleaner.io import limits
from cleaner.io.limits import OLE_MAGIC
from cleaner.io.readers import read_table


def _write_simple_xlsx(path):
    """Create a tiny valid .xlsx (or .xlsm) workbook for testing."""
    wb = Workbook()
    ws = wb.active
    ws.append(["name", "email"])
    ws.append(["Ada", "ada@example.invalid"])
    wb.save(path)


def test_file_size_limit(tmp_path, monkeypatch):
    """Files larger than MAX_FILE_BYTES are rejected before reading."""
    csv_path = tmp_path / "big.csv"
    csv_path.write_text("name,email\nAda,ada@example.invalid\n", encoding="utf-8")
    monkeypatch.setattr(limits, "MAX_FILE_BYTES", 10)
    with pytest.raises(CleanerError, match="too large"):
        read_table(csv_path)


def test_invalid_excel_zip_rejected(tmp_path):
    """A non-zip file renamed to .xlsx is refused with a plain message."""
    bad = tmp_path / "not_a_zip.xlsx"
    bad.write_bytes(b"definitely not a zip file")
    with pytest.raises(CleanerError, match="not a valid zip"):
        read_table(bad)


def test_password_protected_ole_excel_rejected(tmp_path):
    """An OLE2-wrapped password-protected .xlsx instructs the user to remove it in Excel."""
    locked = tmp_path / "locked.xlsx"
    locked.write_bytes(OLE_MAGIC + b"\x00" * 64)
    with pytest.raises(CleanerError, match="Remove the password in Excel"):
        read_table(locked)


def test_excel_total_uncompressed_limit(tmp_path, monkeypatch):
    """Workbooks whose total uncompressed size exceeds MAX_ZIP_UNCOMPRESSED_BYTES are rejected."""
    zip_path = tmp_path / "too_big.xlsx"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sheet1.xml", "A" * 5000)
    monkeypatch.setattr(limits, "MAX_ZIP_UNCOMPRESSED_BYTES", 1000)
    with pytest.raises(CleanerError, match="uncompressed"):
        read_table(zip_path)


def test_excel_compression_ratio_limit(tmp_path, monkeypatch):
    """An entry larger than MAX_ZIP_ENTRY_BYTES with extreme compression ratio is rejected."""
    zip_path = tmp_path / "bomb.xlsx"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sheet1.xml", "0" * 50000)
    monkeypatch.setattr(limits, "MAX_ZIP_ENTRY_BYTES", 1000)
    monkeypatch.setattr(limits, "MAX_ZIP_RATIO", 5)
    with pytest.raises(CleanerError, match="compresses too much"):
        read_table(zip_path)


def test_xlsm_reads_data_and_notes_macros_ignored(tmp_path):
    """A macro-enabled .xlsm workbook is read as data only with an ignored-macros note."""
    xlsm = tmp_path / "macro file.xlsm"
    _write_simple_xlsx(xlsm)
    table = read_table(xlsm)
    assert list(table["name"]) == ["Ada"]
    assert any("macros were ignored" in note.lower() for note in table.attrs["notes"])


def test_csv_with_nul_bytes_rejected_unless_utf16(tmp_path):
    """NUL bytes in a non-UTF-16 CSV fail; UTF-16 with BOM still reads normally."""
    bad = tmp_path / "binary.csv"
    bad.write_bytes(b"name,email\nAda\x00,ada@example.invalid\n")
    with pytest.raises(CleanerError, match="NUL bytes"):
        read_table(bad)

    good = tmp_path / "unicode.csv"
    good.write_bytes("name,email\nAda,ada@example.invalid\n".encode("utf-16"))
    table = read_table(good)
    assert list(table["name"]) == ["Ada"]


def test_normal_csv_and_xlsx_behave_as_before(tmp_path):
    """Normal small CSV and .xlsx files still load cleanly with unchanged data."""
    csv_path = tmp_path / "ok.csv"
    csv_path.write_text("name,email\nAda,ada@example.invalid\n", encoding="utf-8-sig")
    xlsx_path = tmp_path / "ok.xlsx"
    _write_simple_xlsx(xlsx_path)

    assert list(read_table(csv_path)["name"]) == ["Ada"]
    assert list(read_table(xlsx_path)["name"]) == ["Ada"]
