"""Tests for cleaner.crm_job using small synthetic data and tmp_path only."""

import csv
from pathlib import Path

import pytest

from cleaner import crm_job
from cleaner.crm_delivery import write_marker
from cleaner.errors import CleanerError
from cleaner.jobs import add_files, new_job

ENCODING = "utf-8-sig"


def _write_csv(path, headers, rows):
    with path.open("w", encoding=ENCODING, newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerows(rows)


def _setup_job(tmp_path, extra_input=False):
    root = tmp_path / "jobs"
    job = new_job("Test Co", root=root)
    src = tmp_path / "leads.csv"
    _write_csv(
        src,
        ["first_name", "last_name", "email", "company"],
        [["Ada", "Lovelace", "ada@example.invalid", "Analytical Engines"]],
    )
    add_files(job, [src])
    if extra_input:
        src2 = tmp_path / "second.csv"
        _write_csv(src2, ["first_name", "last_name", "email", "company"], [])
        add_files(job, [src2])
    return job


def _fake_settings():
    return {
        "columns": {
            "first_name": {"type": "text", "required": False},
            "last_name": {"type": "text", "required": True},
            "email": {"type": "email", "required": False},
            "company": {"type": "text", "required": True},
        }
    }


def _seed_run_folder(run_dir, merge_rows=()):
    run_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(run_dir / "demo_cleaned.csv", ["_source_row", "first_name", "last_name", "email", "company", "_flags"], [
        ["2", "Ada", "Lovelace", "ada@example.invalid", "Analytical Engines", ""],
    ])
    _write_csv(run_dir / "demo_review.csv", ["_source_row", "first_name", "last_name", "email", "company", "_review_reason"], [])
    _write_csv(run_dir / "demo_errors.csv", ["_source_row", "first_name", "last_name", "email", "company", "_error_reason"], [])
    _write_csv(run_dir / "demo_changes.csv", ["source_row", "record_id", "column", "old_value", "new_value", "action", "applied_to"], [])
    _write_csv(run_dir / "demo_summary.csv", ["Client", "Rows Read", "Cleaned Records", "Needs Review", "Rejected Records"], [
        ["demo", "1", "1", "0", "0"],
    ])
    _write_csv(run_dir / "export_hubspot.csv", ["First Name", "Last Name"], [["Ada", "Lovelace"]])
    _write_csv(run_dir / "export_hubspot_skipped.csv", ["first_name", "skip_reason"], [])
    (run_dir / "client_report.html").write_text("<html><body>OK</body></html>", encoding="utf-8")
    _write_csv(run_dir / "merge_review.csv", ["group", "role", "found_in", "_source_row", "decision"], merge_rows)
    write_marker(run_dir.parents[2], run_dir, "hubspot")


def test_full_run_and_no_early_delivery(tmp_path, monkeypatch, capsys):
    """A full run completes all steps with OK counts and leaves deliver/ empty."""
    job = _setup_job(tmp_path)
    monkeypatch.setattr(crm_job, "load_client", lambda name: _fake_settings())
    exit_code = crm_job.main([str(job), "--client", "test_co", "--target", "hubspot"])
    out = capsys.readouterr().out

    assert exit_code == 0
    for step in ("verify_inputs: OK", "clean_file: OK", "check_run: OK", "merge_review: OK", "export: OK", "client_report: OK"):
        assert step in out
    assert "ada@example.invalid" not in out
    assert list((job / "deliver").iterdir()) == []


def test_tampered_input_stops_immediately(tmp_path, capsys):
    """If an input hash no longer matches job.json, crm_job stops before cleaning."""
    job = _setup_job(tmp_path)
    (job / "input" / "leads.csv").write_text("tampered\n", encoding="utf-8")
    exit_code = crm_job.main([str(job), "--client", "test_co", "--target", "hubspot"])
    out = capsys.readouterr().out

    assert exit_code == 1
    assert "verify_inputs: FAILED" in out
    assert list((job / "output").iterdir()) == []


def test_check_run_failure_stops_before_export(tmp_path, monkeypatch, capsys):
    """Any problem reported by check_run stops the pipeline and delivers nothing."""
    job = _setup_job(tmp_path)
    monkeypatch.setattr(crm_job, "load_client", lambda name: _fake_settings())
    monkeypatch.setattr(crm_job, "check_run", lambda inp, s, rf: ["Count mismatch"])
    exit_code = crm_job.main([str(job), "--client", "test_co", "--target", "hubspot"])
    out = capsys.readouterr().out

    assert exit_code == 1
    assert "check_run: FAILED (1 problem(s))" in out
    assert "export: OK" not in out
    assert list((job / "deliver").iterdir()) == []


def test_approve_refuses_blank_or_wrong_decision(tmp_path):
    """--approve refuses when any merge row has an empty or 'wrong' decision."""
    job = _setup_job(tmp_path)
    run_dir = job / "output" / "demo" / "run1"
    _seed_run_folder(run_dir, merge_rows=[["1", "kept", "cleaned", "2", ""]])
    with pytest.raises(CleanerError, match="empty or 'wrong'"):
        crm_job.approve_job(job)

    _seed_run_folder(run_dir, merge_rows=[["1", "kept", "cleaned", "2", "wrong"]])
    with pytest.raises(CleanerError, match="empty or 'wrong'"):
        crm_job.approve_job(job)
    assert list((job / "deliver").iterdir()) == []


def test_approve_copies_expected_files_only(tmp_path):
    """--approve copies deliverables when merge decisions are valid and skips job.json/input."""
    job = _setup_job(tmp_path)
    run_dir = job / "output" / "demo" / "run1"
    _seed_run_folder(run_dir, merge_rows=[["1", "kept", "cleaned", "2", "correct"], ["", "", "", "", ""]])
    copied = crm_job.approve_job(job)
    delivered = {p.name for p in (job / "deliver").iterdir()}

    assert copied == 7
    assert "demo_cleaned.csv" in delivered
    assert "demo_review.csv" in delivered
    assert "demo_errors.csv" in delivered
    assert "demo_changes.csv" in delivered
    assert "export_hubspot.csv" in delivered
    assert "export_hubspot_skipped.csv" in delivered
    assert "client_report.html" in delivered
    assert "job.json" not in delivered
    assert "leads.csv" not in delivered
    assert "merge_review.csv" not in delivered


def test_multiple_inputs_require_file_flag(tmp_path, monkeypatch):
    """When input/ holds multiple files, crm_job requires --file."""
    job = _setup_job(tmp_path, extra_input=True)
    monkeypatch.setattr(crm_job, "load_client", lambda name: _fake_settings())
    with pytest.raises(CleanerError, match="Use --file"):
        crm_job.run_crm_job(job, "test_co", "hubspot")


def test_real_run_can_be_approved_and_changes_are_caught(tmp_path, monkeypatch):
    """Run then approve with the real folder layout; an edited export is refused."""
    job = _setup_job(tmp_path)
    monkeypatch.setattr(crm_job, "load_client", lambda name: _fake_settings())
    assert crm_job.main([str(job), "--client", "test_co", "--target", "hubspot"]) == 0
    assert crm_job.main([str(job), "--approve"]) == 0
    delivered = {p.name for p in (job / "deliver").iterdir()}
    assert "export_hubspot.csv" in delivered and "merge_review.csv" not in delivered
    next((job / "output").rglob("export_hubspot.csv")).write_text("edited", encoding="utf-8")
    with pytest.raises(CleanerError, match="changed"):
        crm_job.approve_job(job)
    monkeypatch.setattr(crm_job, "check_run", lambda *args: ["problem"])
    assert crm_job.main([str(job), "--client", "test_co", "--target", "hubspot"]) == 1
    with pytest.raises(CleanerError, match="did not finish"):
        crm_job.approve_job(job)
