"""Tests for .ods, .zip and password-protected Excel handling."""

from datetime import date
import zipfile

from openpyxl import Workbook
import pytest

from cleaner.errors import CleanerError
from cleaner.io import limits
from cleaner.io.other_formats import PASSWORD_ENV, extract_single_zip_file
from cleaner.io.readers import read_table


def _write_xlsx(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Leads"
    ws.append(["name", "qty", "joined"])
    ws.append(["Ada", 5.0, date(2026, 3, 4)])
    ws.append([None, None, None])
    ws.append(["Bob", 2, date(2026, 3, 5)])
    wb.save(path)


def _write_ods(path):
    pytest.importorskip("odf")
    from odf.opendocument import OpenDocumentSpreadsheet
    from odf.table import Table, TableCell, TableRow
    from odf.text import P

    doc = OpenDocumentSpreadsheet()
    for title, data in [
        ("One", [["name", "qty", "joined"], ["Ada", 5, date(2026, 3, 4)], ["", "", ""], ["Bob", 2, date(2026, 3, 5)]]),
        ("Two", [["name", "qty"], ["Cam", 9]]),
    ]:
        table = Table(name=title)
        for line in data:
            row = TableRow()
            for val in line:
                if isinstance(val, date):
                    cell = TableCell(valuetype="date", datevalue=val.isoformat())
                    cell.addElement(P(text=val.isoformat()))
                elif isinstance(val, int):
                    cell = TableCell(valuetype="float", value=str(val))
                    cell.addElement(P(text=str(val)))
                else:
                    cell = TableCell(valuetype="string")
                    cell.addElement(P(text=str(val)))
                row.addElement(cell)
            table.addElement(row)
        doc.spreadsheet.addElement(table)
    doc.save(str(path))


def test_ods_rows_sheets_dates_and_all(tmp_path):
    pytest.importorskip("python_calamine")
    path = tmp_path / "client data.ods"
    _write_ods(path)
    table = read_table(path)
    assert list(table.columns) == ["name", "qty", "joined"]
    assert list(table.index) == [2, 4]
    assert table.values.tolist() == [["Ada", "5", "2026-03-04"], ["Bob", "2", "2026-03-05"]]
    assert any(".ods" in n.lower() for n in table.attrs["notes"])

    two = read_table(path, sheet="Two")
    assert list(two["name"]) == ["Cam"] and list(two["qty"]) == ["9"]

    both = read_table(path, sheet="all")
    assert len(both) == 3 and list(both["_sheet"]) == ["One", "One", "Two"]


def test_zip_reads_single_csv_and_ignores_macos_junk(tmp_path):
    zip_path = tmp_path / "leads.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("__MACOSX/._leads.csv", b"junk")
        zf.writestr(".hidden.csv", b"a,b\n1,2\n")
        zf.writestr("folder/leads.csv", "name,email\nAda,ada@example.invalid\n")
    table = read_table(zip_path)
    assert list(table["name"]) == ["Ada"]


def test_zip_temp_folder_is_deleted(tmp_path):
    zip_path = tmp_path / "one.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("leads.csv", "name\nAda\n")
    with extract_single_zip_file(zip_path) as inner:
        assert inner.is_file()
        folder = inner.parent
    assert not folder.exists()


@pytest.mark.parametrize("members", [
    [("a.csv", b"name\nAda\n"), ("b.csv", b"name\nBob\n")],
    [("../escape.csv", b"name\nAda\n")],
    [("/abs.csv", b"name\nAda\n")],
    [("nested.zip", b"PK\x03\x04")],
    [("notes.pdf", b"%PDF-1.4")],
    [],
])
def test_zip_rejects_bad_contents(tmp_path, members):
    zip_path = tmp_path / "bad.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for name, data in members:
            zf.writestr(name, data)
    with pytest.raises(CleanerError):
        read_table(zip_path)


def test_zip_respects_size_and_ratio_limits(tmp_path, monkeypatch):
    zip_path = tmp_path / "bomb.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("leads.csv", "0" * 50000)
    monkeypatch.setattr(limits, "MAX_ZIP_ENTRY_BYTES", 1000)
    monkeypatch.setattr(limits, "MAX_ZIP_RATIO", 5)
    with pytest.raises(CleanerError, match="compresses too much"):
        read_table(zip_path)


def test_zip_rejects_encrypted_entry(tmp_path):
    zip_path = tmp_path / "enc.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("leads.csv", b"secret")
    raw = bytearray(zip_path.read_bytes())
    raw[raw.index(b"PK\x01\x02") + 8] |= 0x1  # mark the entry encrypted in the central directory
    zip_path.write_bytes(bytes(raw))
    with pytest.raises(CleanerError, match="password protected"):
        read_table(zip_path)


def test_password_protected_xlsx_env_and_wrong_password(tmp_path, monkeypatch):
    pytest.importorskip("msoffcrypto")
    from msoffcrypto.format.ooxml import OOXMLFile

    plain = tmp_path / "plain.xlsx"
    enc = tmp_path / "locked.xlsx"
    _write_xlsx(plain)
    with plain.open("rb") as src, enc.open("wb") as dst:
        OOXMLFile(src).encrypt("s3cr3t!", dst)

    monkeypatch.delenv(PASSWORD_ENV, raising=False)
    with pytest.raises(CleanerError, match="ROWMEND_FILE_PASSWORD"):
        read_table(enc)

    monkeypatch.setenv(PASSWORD_ENV, "wrong")
    with pytest.raises(CleanerError, match="Could not unlock"):
        read_table(enc)

    monkeypatch.setenv(PASSWORD_ENV, "s3cr3t!")
    table = read_table(enc)
    assert list(table["name"]) == ["Ada", "Bob"]
    assert list(table.index) == [2, 4]
