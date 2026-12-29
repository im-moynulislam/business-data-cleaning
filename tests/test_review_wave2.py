"""Tests for the bugs found when reviewing Tasks 9 to 13. All data is made up."""

import csv
import json
import shutil
from pathlib import Path

import pytest

from cleaner import client_report, crm_job, jobs
from cleaner.io.readers import read_table
from cleaner.pipeline import clean_file
from cleaner.report_categories import categorise_text
from cleaner.rules.geo import format_country

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = {"columns": {"name": {}, "email": {}, "notes": {}},
            "duplicate_groups": [{"columns": ["email"], "action": "merge"}]}
HEADER = ["name", "email", "notes"]
ROWS = [["A", "a@x.com", "n"], ["A", "a@x.com", "n"], ["B", "b@x.com", "n"]]


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle).writerows(rows)
    return path


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setattr(crm_job, "load_client", lambda name: json.loads(json.dumps(SETTINGS)))
    return jobs.new_job("probe", tmp_path / "jobs root")


def run(job_dir):
    return crm_job.main([str(job_dir), "--client", "probe", "--target", "hubspot"])


@pytest.mark.parametrize("action", [
    "null-like value set to blank", "standardised capitalisation / spaces", "phone number written as 01XXXXXXXXX",
    "ID written in the usual form", "Bangla digits written as 0-9", "replaced using client's rule: paid -> Paid",
    "removed phone separators", "empty value replaced by the default (0)", "removed .0", "number written in words",
    "kept from the duplicate on row 3: unsubscribed must not be lost", "email domain corrected: a.co -> a.com",
    "percent turned into an amount: 5% of 10 = 0.5", "company name written like the other rows of the same company",
    "code written as in the reference list", "empty value filled in from the reference list",
    "code filled in from the product name, using the reference list", "SKU identified from product name 'x'",
    "product name changed to the usual name: a -> b", "Invalid unit_price", "converted to uppercase"])
def test_the_programs_own_texts_are_not_called_other(action):
    assert categorise_text(action) != "other"


def test_report_counts_rows_not_differing_columns(tmp_path):
    source = write_csv(tmp_path / "in.csv", [HEADER, ["A", "a@x.com", "one"], ["B", "a@x.com", "two"]])
    folder = clean_file(source, SETTINGS, "probe", tmp_path / "out")["folder"]
    text = client_report.build_client_report(folder).read_text(encoding="utf-8")
    assert 'Conflicting values across duplicates</td><td class="num">1<' in text


def test_report_on_a_damaged_run_file_gives_a_message(tmp_path, capsys):
    source = write_csv(tmp_path / "in.csv", [HEADER, *ROWS])
    folder = clean_file(source, SETTINGS, "probe", tmp_path / "out")["folder"]
    (folder / "probe_review.csv").write_bytes(b"\xff\xfex")
    assert client_report.main([str(folder)]) == 1
    assert "could not read" in capsys.readouterr().err


@pytest.mark.parametrize("encoding", ["utf16", "UTF_16"])
def test_other_spellings_of_utf16_are_still_read(tmp_path, encoding):
    path = tmp_path / "u.csv"
    path.write_bytes("a,b\n1,2\n".encode("utf-16"))
    assert len(read_table(path, None, {"encoding": encoding})) == 1


def test_approve_refuses_when_merge_rows_were_deleted(job, tmp_path):
    jobs.add_files(job, [write_csv(tmp_path / "in.csv", [HEADER, *ROWS])])
    assert run(job) == 0
    sheet = next(job.glob("output/*/*/merge_review.csv"))
    header = sheet.read_text(encoding="utf-8-sig").splitlines()[0]
    sheet.write_text(header + "\n", encoding="utf-8-sig")
    assert crm_job.main([str(job), "--approve"]) == 1
    assert not list((job / "deliver").iterdir())


def test_a_file_that_was_not_added_is_not_cleaned(job, capsys):
    write_csv(job / "input" / "by_hand.csv", [HEADER, *ROWS])
    assert run(job) == 1
    assert "select_input: FAILED" in capsys.readouterr().out
    assert not list((job / "output").iterdir())


def test_a_missing_header_row_does_not_print_values(job, tmp_path, capsys):
    jobs.add_files(job, [write_csv(tmp_path / "in.csv", [["Zed", "secret@x.com", "hidden"], *ROWS])])
    assert run(job) == 1
    shown = capsys.readouterr()
    assert "secret" not in shown.out + shown.err
    assert "clean_file: FAILED" in shown.out


def test_guide_covers_the_approve_and_client_errors():
    guide = (ROOT / "docs" / "CRM_JOB_GUIDE.md").read_text(encoding="utf-8")
    for message in ("A run file was changed", "did not finish successfully", "No settings for client",
                    "lost its columns", "not added with", "merge rows are missing"):
        assert message in guide


@pytest.mark.xfail(strict=True, reason="Found problem: German names of France and Spain are not known (EXPECTED.md)")
@pytest.mark.parametrize("name, code", [("Frankreich", "FR"), ("Spanien", "ES")])
def test_german_country_names_of_practice_file_b(name, code):
    assert format_country(name, "iso2") == code


def test_an_excel_lock_file_in_input_is_ignored(job, tmp_path):
    jobs.add_files(job, [write_csv(tmp_path / "in.csv", [HEADER, *ROWS])])
    (job / "input" / "~$in.csv").write_text("lock", encoding="utf-8")
    assert run(job) == 0


def test_a_locked_file_during_approve_leaves_nothing_half_delivered(job, tmp_path, monkeypatch, capsys):
    jobs.add_files(job, [write_csv(tmp_path / "in.csv", [HEADER, *ROWS])])
    assert run(job) == 0
    sheet = next(job.glob("output/*/*/merge_review.csv"))
    with sheet.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    for row in rows[1:]:
        if row and row[0]:
            row[-1] = "correct"
    write_csv(sheet, rows)
    real, copied = shutil.copy2, []

    def locked(source, target):
        if len(copied) == 2:
            raise PermissionError("locked")
        copied.append(target)
        return real(source, target)

    monkeypatch.setattr(shutil, "copy2", locked)
    assert crm_job.main([str(job), "--approve"]) == 1
    assert not list((job / "deliver").iterdir())
    assert "Send nothing" in capsys.readouterr().err
