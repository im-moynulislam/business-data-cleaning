"""Reading CSV and Excel files."""

from datetime import date
from datetime import datetime

import openpyxl
import pytest

import cleaner.api as cc
from helpers import write_csv


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_encodings(tmp_path, encoding):
    path = write_csv(tmp_path / "a.csv", ["name"], [["José"]], encoding)
    table = cc.read_table(path)
    assert list(table.columns) == ["name"] and table["name"].iloc[0] == "José"


def test_commas_and_new_lines_inside_quotes(tmp_path):
    path = write_csv(tmp_path / "a.csv", ["a", "b"], [["x,y", "line1\nline2"], ["2", "3"]])
    table = cc.read_table(path)
    assert table["a"].iloc[0] == "x,y"
    assert list(table.index) == [2, 4]


@pytest.mark.parametrize("text", [
    "", "a,b\n", "a,\n1,2\n", "a,A\n1,2\n", "a,b\n1\n", "a,b\n1,2,3\n", 'a,b\n"1,2\n'])
def test_broken_files_stop(tmp_path, text):
    path = tmp_path / "a.csv"
    path.write_text(text)
    with pytest.raises(cc.CleanerError):
        cc.read_table(path)


def test_missing_file_and_old_excel(tmp_path):
    with pytest.raises(cc.CleanerError):
        cc.read_table(tmp_path / "no.csv")
    (tmp_path / "old.xls").write_bytes(b"x")
    with pytest.raises(cc.CleanerError):
        cc.read_table(tmp_path / "old.xls")


def make_excel(path):
    book = openpyxl.Workbook()
    first = book.active
    first.title = "One"
    first.append(["sku", None, "qty", "date"])
    first.append(["007", None, 5.0, datetime(2026, 3, 4)])
    first.append([None, None, None, None])
    first.append(["A", None, 2.5, date(2026, 3, 5)])
    book.create_sheet("Two").append(["x"])
    book["Two"].append([1])
    book.save(path)
    return path


def test_excel_values_rows_and_sheets(tmp_path):
    path = make_excel(tmp_path / "a.xlsx")
    table = cc.read_table(path)
    assert list(table.columns) == ["sku", "qty", "date"]
    assert table.values.tolist() == [["007", "5", "2026-03-04"], ["A", "2.5", "2026-03-05"]]
    assert list(table.index) == [2, 4]
    assert cc.read_table(path, "Two")["x"].iloc[0] == "1"
    with pytest.raises(cc.CleanerError):
        cc.read_table(path, "Three")
