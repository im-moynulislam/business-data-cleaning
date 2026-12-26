"""Files that could go wrong."""

import openpyxl
import pytest

import cleaner.api as cc
from helpers import customer


def test_extra_comma_stops_the_program(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("a,b\n1,2,\n")
    with pytest.raises(cc.CleanerError):
        cc.read_table(path)


def test_empty_file_stops_the_program(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("")
    with pytest.raises(cc.CleanerError):
        cc.read_table(path)


def test_row_numbers_are_right_after_blank_lines(tmp_path):
    path = tmp_path / "blank.csv"
    path.write_text("a,b\n1,2\n\n\n3,4\n")
    assert list(cc.read_table(path).index) == [2, 5]


def test_bangla_text_survives(run):
    assert customer(run, city="ঢাকা")["cleaned"]["city"].iloc[0] == "ঢাকা"


def test_original_file_is_never_modified(run, tmp_path):
    customer(run, name="  RAHIM  ")
    assert "  RAHIM  " in (tmp_path / "input.csv").read_text()


def test_a_second_run_does_not_overwrite_the_first(run):
    assert customer(run)["folder"] != customer(run)["folder"]


def test_excel_report_has_the_same_rows_as_the_csv_files(run):
    result = customer(run)
    book = openpyxl.load_workbook(result["folder"] / "test_report.xlsx")
    for sheet, table in [("Cleaned", "cleaned"), ("Review", "review"),
                         ("Errors", "errors"), ("Changes", "changes")]:
        assert book[sheet].max_row - 1 == len(result[table])
