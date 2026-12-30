"""Tests for TASK 21: names, company variants, and huge CSV cell errors (C-04, C-10)."""

import csv

import pandas as pd
import pytest

from cleaner.errors import CleanerError
from cleaner.io.readers import read_csv_rows
from cleaner.io.sniff import sniff_delimiter
from cleaner.pipeline import clean_file
from cleaner.rules.company import consolidate
from cleaner.rules.names import split_person_name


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
    return {"cleaned": read("cleaned"), "changes": read("changes")}


def test_c04_last_comma_first_and_suffixes():
    assert split_person_name("Smith, John") == ("John", "Smith")
    assert split_person_name("SMITH, JOHN") == ("JOHN", "SMITH")
    assert split_person_name("John Smith, PhD") == ("John", "Smith")
    assert split_person_name("Smith, John, Jr.") == ("John", "Smith")
    assert split_person_name("Smith, Jr.") is None
    assert split_person_name("A, B, C") is None
    assert split_person_name("Sukarno") == ("Sukarno", "")


def test_c04_derive_split_names(tmp_path):
    settings = {
        "columns": {"name": {"case": "name", "strip_titles": True}},
        "derive": [
            {"type": "split", "column": "first", "from": "name", "part": 1},
            {"type": "split", "column": "last", "from": "name", "part": -1},
        ],
    }
    rows = [["SMITH, JOHN"], ["Sukarno"], ["John Smith, PhD"], ["Smith, Jr."]]
    out = _run(tmp_path, ["name"], rows, settings)["cleaned"]
    assert list(out["name"]) == ["Smith, John", "Sukarno", "John Smith, PhD", "Smith, Jr."]
    assert list(out["first"]) == ["John", "Sukarno", "John", ""]
    assert list(out["last"]) == ["Smith", "", "Smith", ""]


def test_c10_company_without_ending_joins_only_unique_full_form():
    # Unique legal ending: "Acme" joins "Acme Inc".
    assert consolidate({1: "Acme Inc", 2: "Acme Inc", 3: "Acme"}) == {3: "Acme Inc"}
    # Two legal endings: "Acme" is left alone.
    assert consolidate({1: "Acme Inc", 2: "Acme Ltd", 3: "Acme"}) == {}
    # Subsidiaries / extra words stay apart.
    rows = {1: "Acme Inc", 2: "Acme", 3: "Acme Holdings Inc", 4: "Acme UK Ltd"}
    assert consolidate(rows) == {2: "Acme Inc"}


def test_c10_company_without_ending_logged_in_changes(tmp_path):
    settings = {"columns": {"id": {}, "company": {"company": True, "company_group": True}}}
    rows = [["1", "Acme Inc"], ["2", "Acme Inc"], ["3", "Acme"]]
    r = _run(tmp_path, ["id", "company"], rows, settings)
    assert list(r["cleaned"]["company"]) == ["Acme Inc", "Acme Inc", "Acme Inc"]
    assert len(r["changes"]) == 1
    assert r["changes"]["old_value"].iloc[0] == "Acme"
    assert r["changes"]["new_value"].iloc[0] == "Acme Inc"


def test_huge_csv_cell_raises_plain_cleaner_error(tmp_path):
    secret = "X" * 140_000  # larger than csv.field_size_limit() (131,072)
    path = tmp_path / "huge.csv"
    path.write_text(f"id,note\n1,{secret}\n", encoding="utf-8")
    with pytest.raises(CleanerError) as info:
        read_csv_rows(path)
    msg = str(info.value)
    assert msg.startswith("The CSV is broken near line")
    assert "131072" in msg
    assert secret[:20] not in msg


def test_huge_csv_cell_in_sniffer_raises_plain_cleaner_error():
    secret = "Z" * 140_000
    with pytest.raises(CleanerError) as info:
        sniff_delimiter(f"id,note\n1,{secret}\n")
    msg = str(info.value)
    assert msg.startswith("The CSV is broken near line")
    assert secret[:20] not in msg
