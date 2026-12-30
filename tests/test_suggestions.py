"""Tests for TASK 22: nicknames, email typo flagging, and client report wording (C-02, C-07, C-16)."""

import csv

import pandas as pd

from cleaner.client_report import build_client_report
from cleaner.pipeline import clean_file
from cleaner.report_categories import categorise_text
from cleaner.rules.names import is_nickname_match


def _run(tmp_path, header, rows, settings):
    """Write a small CSV to tmp_path and run clean_file on it."""
    src = tmp_path / "input.csv"
    with src.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    res = clean_file(src, settings, "demo", tmp_path / "out")
    folder = res["folder"]
    read = lambda name: pd.read_csv(folder / f"demo_{name}.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return {"folder": folder, "cleaned": read("cleaned"), "review": read("review"),
            "errors": read("errors"), "changes": read("changes")}


def test_c02_nickname_matching_helper():
    assert is_nickname_match("Bob Lee", "Robert Lee")
    assert is_nickname_match("Bill Smith", "William Smith")
    assert not is_nickname_match("Bob Lee", "Robert Kim")
    assert not is_nickname_match("Bob Lee", "Bob Lee")
    assert not is_nickname_match("Bob", "Robert")


def test_c02_nickname_goes_to_review_in_merge_rule(tmp_path):
    rows = [
        ["Bob Lee", "bob@acme.com", "01711111111"],
        ["Robert Lee", "bob@acme.com", "01711111111"],
    ]
    settings = {
        "columns": {"name": {}, "email": {"type": "email"}, "phone": {}},
        "duplicate_groups": [{"columns": ["name"], "similar": 0.85, "same_any": ["phone", "email"], "action": "merge"}],
    }
    r = _run(tmp_path, ["name", "email", "phone"], rows, settings)
    assert len(r["errors"]) == 0
    assert len(r["review"]) == 2
    assert set(r["review"]["name"]) == {"Bob Lee", "Robert Lee"}


def test_c07_email_typo_flagged_without_changing_value(tmp_path):
    settings = {"columns": {"id": {}, "email": {"type": "email"}}}
    r = _run(tmp_path, ["id", "email"], [["1", "a@gmial.com"]], settings)
    assert len(r["errors"]) == 0
    assert r["cleaned"]["email"].iloc[0] == "a@gmial.com"
    assert "possible email typo" in r["cleaned"]["_flags"].iloc[0]
    assert "gmail.com" in r["cleaned"]["_flags"].iloc[0]

    report_html = build_client_report(r["folder"]).read_text(encoding="utf-8")
    assert "Possible email typo" in report_html
    assert "a@gmial.com" not in report_html
    assert "gmail.com" not in report_html


def test_c07_report_category_strips_suggestion():
    assert categorise_text("possible email typo (did you mean gmail.com?)") == "Possible email typo"


def test_c16_client_report_explains_mailbox_existence(tmp_path):
    settings = {"columns": {"id": {}, "email": {"type": "email"}}}
    r = _run(tmp_path, ["id", "email"], [["1", "a@example.com"]], settings)
    page = build_client_report(r["folder"]).read_text(encoding="utf-8").lower()
    assert "does not prove" in page and "mailbox" in page and "exist" in page
