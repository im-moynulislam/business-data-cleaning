"""Tests for cleaner.advisor (privacy markers, edge cases, and rule firing)."""

import csv

import pandas as pd
import pytest

from cleaner import advisor
from cleaner.errors import CleanerError

ENC = "utf-8-sig"


def _write_csv(path, headers, rows):
    with path.open("w", encoding=ENC, newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerows(rows)


def test_file_advice_never_prints_marker_values_and_fires_rules(tmp_path, capsys):
    src = tmp_path / "client.csv"
    marker = "ZZZ_SECRET_MARKER_9911"
    _write_csv(
        src,
        ["first_name", "email", "phone", "signup_date", "country", "company", "postal_code", "unsubscribed"],
        [
            [f"{marker}A", f"{marker}1@example.invalid", "01711111111", "03/15/2025", "BD", f"{marker}Co", "02138", "yes"],
            [f"{marker}B", f"{marker}2@example.invalid", "01722222222", "15/03/2025", "US", f"{marker}Ltd", "00501", "no"],
        ],
    )
    assert advisor.main(["file", str(src)]) == 0
    out = capsys.readouterr().out
    assert marker not in out
    assert "looks like" in out.lower()
    assert "unsubscribed" in out
    assert "Mixed day/month" in out
    assert "Leading zeros" in out


def test_file_advice_empty_and_one_row_dataframe():
    empty_df = pd.DataFrame(columns=["email", "name"])
    empty_text = advisor.format_advice(advisor._advise_dataframe(empty_df))
    assert "no data rows" in empty_text.lower()

    one_df = pd.DataFrame([{"email": "a@example.invalid", "name": "Ada"}])
    one_text = advisor.format_advice(advisor._advise_dataframe(one_df))
    assert "Only 1 data row" in one_text
    assert "Mixed day/month" not in one_text
    assert "Leading zeros" not in one_text
    assert "Over" not in one_text


def test_file_advice_over_100k_rule(monkeypatch):
    monkeypatch.setattr(advisor, "ROW_LIMIT", 2)
    df = pd.DataFrame([{"name": "A"}, {"name": "B"}, {"name": "C"}])
    text = advisor.format_advice(advisor._advise_dataframe(df))
    assert "Large file" in text


def test_run_advice_categories_merges_and_no_marker_values(tmp_path, capsys):
    run = tmp_path / "run1"
    run.mkdir()
    marker = "QQQ_PRIVATE_8844"
    _write_csv(run / "c_cleaned.csv", ["_source_row", "email", "_flags"], [["2", f"{marker}@example.invalid", ""]])
    _write_csv(run / "c_review.csv", ["_source_row", "email", "_review_reason"], [
        ["3", f"{marker}b@example.invalid", f"email: invalid value '{marker}bad'"],
    ])
    _write_csv(run / "c_errors.csv", ["_source_row", "email", "_error_reason"], [
        ["4", f"{marker}c@example.invalid", "Merged into row 2 (same email)"],
    ])
    _write_csv(run / "c_summary.csv", ["Client", "Rows Read", "Cleaned Records", "Needs Review", "Rejected Records"], [
        ["demo", "3", "1", "1", "1"],
    ])
    _write_csv(run / "merge_review.csv", ["group", "role", "_source_row", "decision"], [
        ["1", "kept", "2", ""],
        ["1", "removed", "4", ""],
    ])

    assert advisor.main(["run", str(run)]) == 0
    out = capsys.readouterr().out
    assert marker not in out
    assert "2 merge row(s) still need to be checked" in out
    assert "33.3%" in out
    assert "Next step" in out


def test_missing_run_folder_gives_clear_error(tmp_path, capsys):
    missing = tmp_path / "does_not_exist"
    with pytest.raises(CleanerError, match="does not exist"):
        advisor.advise_run(missing)
    assert advisor.main(["run", str(missing)]) == 1
    assert "Error:" in capsys.readouterr().err
