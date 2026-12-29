"""Tests for cleaner.merge_review."""

import csv
from pathlib import Path

import pandas as pd
import pytest

from cleaner.errors import CleanerError
from cleaner.merge_review import build_merge_review, main
from cleaner.pipeline import clean_file


def _write_csv(path, headers, rows):
    """Write a UTF-8 with BOM CSV file for test fixtures."""
    with Path(path).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def _read_raw_rows(path):
    """Read raw CSV rows including blank separator lines."""
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.reader(handle))


def _read_df(path):
    """Read CSV strictly as text using the project convention."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def test_build_merge_review_from_clean_file(tmp_path):
    """A real clean_file run with merging produces a grouped merge_review.csv."""
    src = tmp_path / "leads.csv"
    _write_csv(
        src,
        ["lead_id", "first_name", "last_name", "email", "phone", "company"],
        [
            ["1", "Alice", "Smith", "alice@example.com", "+1 555 123 4567", "Acme Inc."],
            ["2", "Alice", "Smith", "alice@example.com", "", "Acme, Inc."],
            ["3", "Bob", "Jones", "bob@example.com", "+1 555 987 6543", "Beta LLC"],
        ],
    )
    settings = {
        "columns": {
            "lead_id": {"type": "text", "missing": "reject", "duplicate": "ignore"},
            "first_name": {"case": "name"},
            "last_name": {"case": "name"},
            "email": {"type": "email", "case": "lower"},
            "phone": {"phone": "intl"},
            "company": {"company": True},
            "full_name": {},
        },
        "derive": [
            {"type": "concat", "column": "full_name", "from": ["first_name", "last_name"], "separator": " "}
        ],
        "duplicate_groups": [
            {"columns": ["full_name"], "similar": 0.85, "same_any": ["email", "phone"], "action": "merge"}
        ],
    }

    result = clean_file(src, settings, "test_run", output_folder=tmp_path / "out")
    out_path, groups, rows = build_merge_review(result["folder"])

    assert out_path == Path(result["folder"]) / "merge_review.csv"
    assert groups == 1
    assert rows == 2

    df = _read_df(out_path)
    assert list(df["role"]) == ["kept", "removed"]
    assert list(df["group"]) == ["1", "1"]
    assert df.loc[0, "found_in"] in ("cleaned", "review")
    assert df.loc[1, "found_in"] == "errors"
    assert df.loc[0, "decision"] == ""
    assert df.loc[1, "decision"] == ""
    assert "company" not in df.loc[1, "differs"]  # punctuation/case ignored


def test_chains_and_rejected_kept_row(tmp_path):
    """Merge chains A -> B -> C group under C, and rejected kept rows are marked."""
    run = tmp_path / "run folder ä"
    run.mkdir()
    _write_csv(run / "c_cleaned.csv", ["_source_row", "name", "email", "_flags"], [
        ["2", "Alice", "alice@example.com", ""],
    ])
    _write_csv(run / "c_review.csv", ["_source_row", "name", "email", "_review_reason"], [])
    _write_csv(run / "c_errors.csv", ["_source_row", "name", "email", "_error_reason"], [
        ["3", "Alice", "a2@example.com", "Merged into row 2 (same name)"],
        ["4", "alice", "a3@example.com", "Merged into row 3 (same name)"],
        ["10", "Cara", "bad", "Invalid email"],
        ["11", "Cara", "bad2", "Merged into row 10 (same name)"],
    ])

    out_path, groups, rows = build_merge_review(run)
    assert groups == 2
    assert rows == 5

    raw = _read_raw_rows(out_path)
    assert raw[0] == ["group", "role", "found_in", "_source_row", "name", "email", "differs", "decision"]
    assert raw[1][:4] == ["1", "kept", "cleaned", "2"]
    assert raw[2][:4] == ["1", "removed", "errors", "3"]
    assert raw[3][:4] == ["1", "removed", "errors", "4"]
    assert raw[4] == []
    assert raw[5][:4] == ["2", "kept", "errors", "10"]
    assert raw[5][6] == "kept row was rejected"
    assert raw[6][:4] == ["2", "removed", "errors", "11"]
    assert raw[6][6] == "email"
    assert raw[7] == []


def test_formula_protection_and_safe_numbers_or_phones(tmp_path):
    """Formula-like prefixes get a leading apostrophe; numbers and phones do not."""
    run = tmp_path / "run"
    run.mkdir()
    _write_csv(
        run / "p_cleaned.csv",
        ["_source_row", "formula", "at_val", "tab_val", "bad_plus", "bad_minus", "phone", "neg_num", "_flags"],
        [["1", "=SUM(A1)", "@cmd", "\thello", "+cmd|calc", "-2+3", "+1 (555) 123-4567", "-42.5", ""]],
    )
    _write_csv(run / "p_review.csv", ["_source_row", "_review_reason"], [])
    _write_csv(
        run / "p_errors.csv",
        ["_source_row", "formula", "at_val", "tab_val", "bad_plus", "bad_minus", "phone", "neg_num", "_error_reason"],
        [["2", "=1+1", "@foo", "\tbar", "+=1", "-abc", "+44 20 7946 0958", "-100", "Merged into row 1 (same phone)"]],
    )

    out_path, _, _ = build_merge_review(run)
    raw = _read_raw_rows(out_path)
    kept, removed = raw[1], raw[2]
    # columns: group, role, found_in, _source_row, formula, at_val, tab_val, bad_plus, bad_minus, phone, neg_num
    assert kept[4] == "'=SUM(A1)"
    assert kept[5] == "'@cmd"
    assert kept[6] == "'\thello"
    assert kept[7] == "'+cmd|calc"
    assert kept[8] == "'-2+3"
    assert kept[9] == "+1 (555) 123-4567"
    assert kept[10] == "-42.5"
    assert removed[4] == "'=1+1"
    assert removed[5] == "'@foo"
    assert removed[6] == "'\tbar"
    assert removed[7] == "'+=1"
    assert removed[8] == "'-abc"
    assert removed[9] == "+44 20 7946 0958"
    assert removed[10] == "-100"


def test_no_merges_writes_header_only(tmp_path, capsys):
    """When there are no merges, only the header is written and stdout says so."""
    run = tmp_path / "run"
    run.mkdir()
    _write_csv(run / "n_cleaned.csv", ["_source_row", "name", "_flags"], [["1", "Ann", ""]])
    _write_csv(run / "n_review.csv", ["_source_row", "name", "_review_reason"], [])
    _write_csv(run / "n_errors.csv", ["_source_row", "name", "_error_reason"], [["2", "SECRET_VAL", "Bad row"]])

    assert main([str(run)]) == 0
    captured = capsys.readouterr()
    assert "No merges found" in captured.out
    assert "SECRET_VAL" not in captured.out

    raw = _read_raw_rows(run / "merge_review.csv")
    assert raw == [["group", "role", "found_in", "_source_row", "name", "differs", "decision"]]


def test_missing_or_duplicate_run_files_error(tmp_path):
    """Missing or ambiguous run files raise a clear CleanerError."""
    run = tmp_path / "incomplete"
    run.mkdir()
    _write_csv(run / "a_cleaned.csv", ["_source_row", "name", "_flags"], [])
    with pytest.raises(CleanerError, match=r"\*_review\.csv"):
        build_merge_review(run)

    _write_csv(run / "a_review.csv", ["_source_row", "name", "_review_reason"], [])
    _write_csv(run / "b_review.csv", ["_source_row", "name", "_review_reason"], [])
    _write_csv(run / "a_errors.csv", ["_source_row", "name", "_error_reason"], [])
    with pytest.raises(CleanerError, match="found 2"):
        build_merge_review(run)


def test_second_run_extensions_and_missing_columns(tmp_path):
    """Running twice works; extensions stay as they are; absent columns are not differences."""
    run = tmp_path / "run"
    run.mkdir()
    _write_csv(run / "m_cleaned.csv", ["_source_row", "phone", "full_name"],
               [["2", "+15551234567;ext=12", "A B"]])
    _write_csv(run / "m_review.csv", ["_source_row", "phone"], [])
    _write_csv(run / "m_errors.csv", ["_source_row", "phone", "_error_reason"],
               [["3", "+1 555 123 4567 ;ext=12", "Merged into row 2 (same phone)"]])
    build_merge_review(run)
    out_path, groups, _ = build_merge_review(run)
    raw = _read_raw_rows(out_path)
    assert groups == 1
    assert raw[1][4] == "+15551234567;ext=12"
    assert "full_name" not in raw[2][6]
