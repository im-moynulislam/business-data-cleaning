"""The streaming Excel writer compared with the old openpyxl one, and its limits."""

import datetime as dt
import time
import zipfile

import numpy as np
import openpyxl
import pandas as pd
import pytest
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill

from cleaner.io import writers
from cleaner.io.writers import write_excel_report


# ---- private copy of the old implementation, kept only for comparison ----
def _is_text(series):
    return series.dtype == object or pd.api.types.is_string_dtype(series)


def _old_clean_text(table):
    safe = table.copy()
    for column in safe.columns:
        if _is_text(safe[column]):
            has = safe[column].map(lambda v: isinstance(v, str) and ILLEGAL_CHARACTERS_RE.search(v) is not None)
            if has.any():
                safe[column] = safe[column].map(lambda v: ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v)
    return safe


def _old_write_excel_report(path, sheets, note=None):
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for title, table in sheets.items():
            safe = _old_clean_text(table)
            safe.to_excel(writer, sheet_name=title, index=False)
            ws = writer.sheets[title]
            ws.freeze_panes = "A2"
            for position, column in enumerate(safe.columns, start=1):
                values = safe[column]
                if _is_text(values):
                    for row in [i for i, v in enumerate(values) if isinstance(v, str) and v.startswith("=")]:
                        ws.cell(row=row + 2, column=position).data_type = "s"
                head = values.iloc[:499]
                width = max([len(str(column))] + [len(str(v) if not pd.isna(v) and v else "") for v in head])
                ws.column_dimensions[ws.cell(row=1, column=position).column_letter].width = min(width + 3, 60)
        if note:
            ws = writer.sheets[next(iter(sheets))]
            ws.insert_rows(1, 2)
            last = max(ws.max_column, 6)
            ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last)
            cell = ws["A1"]
            cell.value = "Important: " + ILLEGAL_CHARACTERS_RE.sub("", note)
            cell.data_type = "s"
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", start_color="FFF2CC")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            ws.row_dimensions[1].height = 45
            ws.freeze_panes = "A4"


# ---- helpers ----
def _mixed_table():
    texts = ["=1+1", "+44 20 7946 0958", "-5", "007", "http://example.com", "@name", "a\tb",
             "ok 😀", "বাংলা লেখা", "中文内容", "bell\x07here", "x" * 40_000, "", "line\nbreak"]
    n = len(texts)

    def fill(values):
        return (values * n)[:n]

    return pd.DataFrame({
        "text": texts,
        "int": range(n),
        "float": fill([1.5, np.nan, -2.25, 0.0, np.inf, -np.inf]),
        "none": pd.Series(fill([None, "a"]), dtype=object),
        "Int64": pd.array(fill([1, None, 3]), dtype="Int64"),
        "bool": fill([True, False]),
        "when": pd.to_datetime(fill(["2024-03-05 13:14:15", None])),
        "day": pd.Series(fill([dt.date(2024, 3, 5), None]), dtype=object),
        "=header": fill(["v"]),
    })


def _widths(sheet):
    """{column number: width}. One <col> element can cover several columns."""
    return {col: d.width for d in sheet.column_dimensions.values() if d.width
            for col in range(d.min, d.max + 1)}


def _rows(sheet):
    return [list(row) for row in sheet.iter_rows(values_only=True)]


# ---- old and new give the same workbook ----
@pytest.mark.filterwarnings("ignore:Cell contents too long")
@pytest.mark.parametrize("note", [None, "Stock is not verified.\x07"])
def test_same_as_old_writer(tmp_path, note):
    table = _mixed_table()
    plain = table.drop(columns="=header")  # the old writer turns a header "=..." into a formula
    sheets = {"First": plain, "Second": pd.DataFrame({"a": [1], "b": ["x"]})}
    _old_write_excel_report(tmp_path / "old.xlsx", sheets, note)
    write_excel_report(tmp_path / "new.xlsx", sheets, note)
    old = openpyxl.load_workbook(tmp_path / "old.xlsx")
    new = openpyxl.load_workbook(tmp_path / "new.xlsx")
    assert new.sheetnames == old.sheetnames
    for name in old.sheetnames:
        a, b = old[name], new[name]
        assert b.freeze_panes == a.freeze_panes
        assert (b.max_row, b.max_column) == (a.max_row, a.max_column)
        for row_a, row_b in zip(a.iter_rows(), b.iter_rows()):
            for x, y in zip(row_a, row_b):
                assert y.value == x.value, x.coordinate
                if x.value is not None:
                    assert y.data_type == x.data_type, x.coordinate
                    assert y.number_format == x.number_format, x.coordinate
                    assert (y.font.b, y.border.top.style, y.alignment.horizontal) == (
                        x.font.b, x.border.top.style, x.alignment.horizontal), x.coordinate
        wa, wb = _widths(a), _widths(b)
        assert wa.keys() == wb.keys()
        assert all(abs(wa[c] - wb[c]) <= 1 for c in wa)
    a, b = old["First"], new["First"]
    if note:
        assert b["A1"].value == a["A1"].value == "Important: Stock is not verified."
        assert b["A1"].font.b and b["A1"].fill.fill_type == "solid"
        assert b["A1"].fill.start_color.rgb.endswith("FFF2CC")
        assert b["A1"].alignment.wrap_text and b["A1"].alignment.vertical == "center"
        assert [str(r) for r in b.merged_cells.ranges] == [str(r) for r in a.merged_cells.ranges]
        assert b.row_dimensions[1].height == a.row_dimensions[1].height == 45
        assert b.freeze_panes == "A4"
    else:
        assert b.freeze_panes == "A2"


def test_no_formulas_and_no_links(tmp_path):
    write_excel_report(tmp_path / "r.xlsx", {"S": _mixed_table()}, "=HYPERLINK(1)")
    sheet = openpyxl.load_workbook(tmp_path / "r.xlsx")["S"]
    cells = [c for row in sheet.iter_rows() for c in row]
    formula = next(c for c in cells if c.value == "=1+1")
    assert formula.data_type == "s"
    assert not any(c.data_type == "f" or c.hyperlink for c in cells)
    assert any(c.value == "=header" for c in cells)
    assert any(c.value == "007" for c in cells)
    assert max(len(c.value) for c in cells if isinstance(c.value, str)) == 32_767
    with zipfile.ZipFile(tmp_path / "r.xlsx") as z:
        xml = z.read("xl/worksheets/sheet1.xml")
    assert b"<f>" not in xml and b"<hyperlink" not in xml


def test_formula_cell_type_is_string(tmp_path):
    write_excel_report(tmp_path / "r.xlsx", {"S": pd.DataFrame({"a": ["=1+1"]})})
    cell = openpyxl.load_workbook(tmp_path / "r.xlsx")["S"]["A2"]
    assert cell.value == "=1+1"
    # XlsxWriter's constant_memory mode stores text inline; openpyxl reports that as "s"
    assert cell.data_type == "s"


def test_characters_that_would_corrupt_the_file_are_removed(tmp_path):
    write_excel_report(tmp_path / "r.xlsx", {"S": pd.DataFrame({"a": ["a\ufffeb\uffffc\x00"]})})
    assert openpyxl.load_workbook(tmp_path / "r.xlsx")["S"]["A2"].value == "abc"


def test_carriage_returns_become_one_newline(tmp_path):
    # Not compared with the old writer: on Windows it turned "\r\n" into two line breaks.
    write_excel_report(tmp_path / "r.xlsx", {"S": pd.DataFrame({"a": ["line\r\nbreak\rend"]})})
    assert openpyxl.load_workbook(tmp_path / "r.xlsx")["S"]["A2"].value == "line\nbreak\nend"


# ---- limits ----
def test_long_data_sheet_continues_and_changes_is_capped(tmp_path, monkeypatch):
    monkeypatch.setattr(writers, "EXCEL_MAX_ROWS", 50)
    monkeypatch.setattr(writers, "EXCEL_CHANGES_LIMIT", 30)
    monkeypatch.setattr(writers, "CHUNK_ROWS", 7)
    table = pd.DataFrame({"n": range(120)})
    write_excel_report(tmp_path / "r.xlsx", {"Cleaned": table, "Changes": table})
    book = openpyxl.load_workbook(tmp_path / "r.xlsx")
    assert book.sheetnames == ["Cleaned", "Cleaned 2", "Cleaned 3", "Changes"]
    parts = [_rows(book[name]) for name in book.sheetnames[:3]]
    assert [len(p) - 1 for p in parts] == [49, 49, 22]
    assert all(p[0] == ["n"] for p in parts)
    assert [r[0] for p in parts for r in p[1:]] == list(range(120))
    assert all(book[name].freeze_panes == "A2" for name in book.sheetnames[:3])
    changes = book["Changes"]
    notice = changes["A1"].value
    assert changes["A1"].font.b and "120" in notice and "first 30" in notice and "*_changes.csv" in notice
    assert changes["A2"].value is None and changes["A3"].value == "n" and changes.freeze_panes == "A4"
    assert [r[0] for r in _rows(changes)[3:]] == list(range(30))


def test_note_counts_toward_the_row_limit_and_is_repeated(tmp_path, monkeypatch):
    monkeypatch.setattr(writers, "EXCEL_MAX_ROWS", 10)
    write_excel_report(tmp_path / "r.xlsx", {"Inventory": pd.DataFrame({"n": range(12)})}, "check stock")
    book = openpyxl.load_workbook(tmp_path / "r.xlsx")
    assert book.sheetnames == ["Inventory", "Inventory 2"]
    for sheet in book:
        assert sheet.max_row <= 10 and sheet.freeze_panes == "A4"
        assert sheet["A1"].value == "Important: check stock"
    assert [r[0] for s in book for r in _rows(s)[3:]] == list(range(12))


def test_exactly_full_sheet_and_uncapped_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(writers, "EXCEL_MAX_ROWS", 50)
    monkeypatch.setattr(writers, "EXCEL_CHANGES_LIMIT", 30)
    write_excel_report(tmp_path / "r.xlsx", {"Cleaned": pd.DataFrame({"n": range(49)}),
                                             "Changes": pd.DataFrame({"n": range(30)})})
    book = openpyxl.load_workbook(tmp_path / "r.xlsx")
    assert book.sheetnames == ["Cleaned", "Changes"]
    assert book["Changes"]["A1"].value == "n" and book["Changes"].max_row == 31


def test_long_sheet_names_stay_short_and_unique(tmp_path, monkeypatch):
    monkeypatch.setattr(writers, "EXCEL_MAX_ROWS", 3)
    title = "A" * 31
    other = "A" * 29 + " 2"  # the name the first continuation would otherwise take
    table = pd.DataFrame({"n": range(23)})
    write_excel_report(tmp_path / "r.xlsx", {other: table.head(1), title: table})
    names = openpyxl.load_workbook(tmp_path / "r.xlsx").sheetnames
    assert len(names) == 13
    assert all(len(n) <= 31 for n in names)
    assert len({n.lower() for n in names}) == len(names)


def test_empty_table(tmp_path):
    write_excel_report(tmp_path / "r.xlsx", {"Errors": pd.DataFrame(columns=["a", "b"])})
    sheet = openpyxl.load_workbook(tmp_path / "r.xlsx")["Errors"]
    assert _rows(sheet) == [["a", "b"]] and sheet.freeze_panes == "A2"


def test_unwritable_path_still_raises_oserror(tmp_path):
    with pytest.raises(OSError):
        write_excel_report(tmp_path / "missing" / "r.xlsx", {"S": pd.DataFrame({"a": [1]})})


def test_large_table(tmp_path):
    rows = 300_000
    table = pd.DataFrame({"a": range(rows), "b": ["text"] * rows, "c": [1.5] * rows,
                          "d": [True] * rows, "e": ["007"] * rows, "f": [None] * rows})
    started = time.perf_counter()
    write_excel_report(tmp_path / "r.xlsx", {"Cleaned": table})
    assert time.perf_counter() - started < 60
    book = openpyxl.load_workbook(tmp_path / "r.xlsx", read_only=True)
    assert sum(1 for _ in book["Cleaned"].iter_rows(values_only=True)) == rows + 1
    book.close()