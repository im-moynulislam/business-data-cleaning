"""Tests for the bugs found when reviewing Tasks 4 to 8. All data is made up."""

import csv
import json

import pandas as pd
import pytest

from cleaner import check_run, exports, jobs, merge_review
from cleaner.client_report import _count_categories
from cleaner.errors import CleanerError
from cleaner.pipeline import clean_file

MERGE_EMAIL = {"columns": ["email"], "action": "merge"}
MERGE_PHONE = {"columns": ["phone"], "action": "merge"}


def make_run(tmp_path, header, rows, settings=None, **columns):
    if settings is None:
        settings = {"columns": {"name": {}, "email": {}, "phone": {}, **columns},
                    "duplicate_groups": [MERGE_EMAIL]}
    source = tmp_path / "in file.csv"
    with source.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle).writerows([header, *rows])
    return source, settings, clean_file(source, settings, "probe", tmp_path / "out")["folder"]


def read(folder, kind):
    return pd.read_csv(folder / f"probe_{kind}.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")


@pytest.mark.parametrize("column", ["OptedOut", "optedout"])
def test_opted_out_written_as_one_word_survives_a_merge(tmp_path, column):
    _, _, folder = make_run(tmp_path, ["name", "email", "phone", column],
                            [["A", "a@x.com", "1", "no"], ["A", "a@x.com", "1", "yes"]])
    assert read(folder, "cleaned")[column].tolist() == ["yes"]


def test_disagreement_follows_the_row_through_a_second_merge(tmp_path):
    settings = {"columns": {"name": {}, "email": {}, "phone": {}, "city": {}},
                "duplicate_groups": [MERGE_EMAIL, MERGE_PHONE]}
    _, _, folder = make_run(tmp_path, ["name", "email", "phone", "unsubscribed", "city"],
                            [["Ann", "a@x.com", "111", "no", ""], ["Ann", "a@x.com", "", "maybe", ""],
                             ["Ann", "c@x.com", "111", "no", "Dhaka"]], settings)
    assert read(folder, "cleaned").empty
    assert "maybe" in read(folder, "review")["_review_reason"].iloc[0]


def test_refusal_on_a_rejected_duplicate_sends_the_first_row_to_review(tmp_path):
    settings = {"columns": {"name": {}, "email": {"duplicate": "reject"}, "phone": {}}}
    _, _, folder = make_run(tmp_path, ["name", "email", "phone", "unsubscribed"],
                            [["A", "a@x.com", "1", "no"], ["A", "a@x.com", "1", "yes"]], settings)
    assert read(folder, "cleaned").empty
    assert read(folder, "review")["unsubscribed"].tolist() == ["no"]
    assert len(read(folder, "errors")) == 1


@pytest.mark.parametrize("first, second", [("রিমা", "রামা"), ("सीता", "साता"), ("House 1", "House 2")])
def test_merged_values_that_differ_are_reviewed(tmp_path, first, second):
    _, _, folder = make_run(tmp_path, ["name", "email", "phone", "note"],
                            [["Ann", "a@x.com", "1", first], ["Ann", "a@x.com", "1", second]], note={})
    assert read(folder, "cleaned").empty and len(read(folder, "review")) == 1


def test_different_bangla_names_are_not_fuzzy_merged(tmp_path):
    settings = {"columns": {"name": {}, "email": {}, "phone": {}},
                "duplicate_groups": [{"columns": ["name"], "similar": 0.9, "same": ["phone"], "action": "merge"}]}
    _, _, folder = make_run(tmp_path, ["name", "email", "phone"],
                            [["রিমা", "a@x.com", "1"], ["রামা", "b@x.com", "1"]], settings)
    assert len(read(folder, "cleaned")) == 2


def test_merge_review_keeps_its_own_decision_column_and_safe_headers(tmp_path):
    _, _, folder = make_run(tmp_path, ["name", "email", "phone", "decision", "=cmd()"],
                            [["A", "a@x.com", "1", "correct", "z"]] * 2)
    path, _, _ = merge_review.build_merge_review(folder)
    table = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    assert set(table["decision"]) == {""}
    assert "'=cmd()" in table.columns and "decision (file)" in table.columns


@pytest.mark.parametrize("old, new", [(b"007", b"7"), (b"+8801711", b"8801711")])
def test_check_run_reports_a_lost_zero_or_plus(tmp_path, old, new):
    source, settings, folder = make_run(tmp_path, ["name", "email", "phone", "code"],
                                        [["A", "a@x.com", "+8801711", "007"]], code={})
    assert check_run.check_run(source, settings, folder) == []
    cleaned = folder / "probe_cleaned.csv"
    cleaned.write_bytes(cleaned.read_bytes().replace(old, new))
    assert check_run.check_run(source, settings, folder)


def test_check_run_never_shows_values_from_a_damaged_file(tmp_path, capsys):
    source, settings, folder = make_run(tmp_path, ["name", "email", "phone"], [["A", "a@x.com", "1"]])
    table = read(folder, "cleaned")
    table["_source_row"] = "secret@x.com"
    table.to_csv(folder / "probe_cleaned.csv", index=False, encoding="utf-8-sig")
    assert "secret" not in " ".join(check_run.check_run(source, settings, folder))
    (folder / "probe_cleaned.csv").write_bytes(b"\xff\xfe\x00bad")
    saved = tmp_path / "s.json"
    saved.write_text(json.dumps(settings), encoding="utf-8")
    assert check_run.main([str(source), str(folder), "--settings", str(saved)]) == 1
    assert "could not read" in capsys.readouterr().err


def test_export_counts_mapped_columns_as_required_fields(tmp_path):
    settings = {"columns": {"surname": {}, "org": {}}}
    _, _, folder = make_run(tmp_path, ["surname", "org"], [["Li", "Acme"]], settings)
    result = exports.export_run(folder, "salesforce", {"surname": "Last Name", "org": "Company"})
    assert (result["exported"], result["skipped"]) == (1, 0)


def test_export_refuses_two_columns_with_one_header(tmp_path):
    settings = {"columns": {"phone": {}, "mobile": {}}}
    _, _, folder = make_run(tmp_path, ["phone", "mobile"], [["1", "2"]], settings)
    with pytest.raises(CleanerError):
        exports.export_run(folder, "hubspot", {"mobile": "Phone Number"})


def test_one_damaged_job_file_does_not_break_the_list(tmp_path):
    good = jobs.new_job("good", tmp_path / "jobs root")
    bad = jobs.new_job("bad", tmp_path / "jobs root")
    (bad / "job.json").write_bytes(b"\xff\xfe{")
    assert [path for path, _ in jobs.list_jobs(tmp_path / "jobs root")] == [good.resolve()]
    with pytest.raises(CleanerError):
        jobs.delete_job(bad, "bad")


def test_check_run_accepts_a_number_column_written_without_its_zero(tmp_path):
    source, settings, folder = make_run(tmp_path, ["name", "email", "phone", "quantity"],
                                        [["A", "a@x.com", "1", "02"]], quantity={"type": "whole_number"})
    cleaned = folder / "probe_cleaned.csv"
    cleaned.write_bytes(cleaned.read_bytes().replace(b",02,", b",2,"))
    assert check_run.check_run(source, settings, folder) == []


def test_lost_refusal_reason_has_its_own_report_category(tmp_path):
    settings = {"columns": {"name": {}, "email": {"duplicate": "reject"}, "phone": {}}}
    _, _, folder = make_run(tmp_path, ["name", "email", "phone", "unsubscribed"],
                            [["A", "a@x.com", "1", "no"], ["A", "a@x.com", "1", "yes"]], settings)
    found = _count_categories(read(folder, "review")["_review_reason"], split_semi=True)
    assert found == [("Possible refusal on a rejected duplicate", 1)]
