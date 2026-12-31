"""TASK 23: an export must never be silently empty. All rows here are made up."""

import csv
import json

import pytest

from cleaner import crm_job, exports
from cleaner.crm_delivery import write_marker
from cleaner.errors import CleanerError
from cleaner.jobs import add_files, new_job

ORG_COLUMNS = ["business_name", "contact_phone", "internet"]
ORG_ROWS = [["Made Up Bakery", "212-555-0101", "bakery.example"],
            ["Pretend Garage", "212-555-0102", "garage.example"]]


def _csv(path, headers, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle).writerows([headers, *rows])


def _rows(path):
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.reader(handle))


def _run_folder(tmp_path, headers, rows):
    run = tmp_path / "run folder é"
    run.mkdir()
    _csv(run / "d_cleaned.csv", ["_source_row", *headers, "_flags"],
         [[str(n), *row, ""] for n, row in enumerate(rows, 2)])
    return run


def _job(tmp_path, monkeypatch, headers=ORG_COLUMNS, rows=ORG_ROWS):
    job = new_job("demo", root=tmp_path / "jobs root")
    source = tmp_path / "orgs.csv"
    _csv(source, headers, rows)
    add_files(job, [source])
    monkeypatch.setattr(crm_job, "load_client", lambda name: {"columns": {h: {} for h in headers}})
    return job


def _args(job, *extra):
    return [str(job), "--client", "demo", "--target", "hubspot", *extra]


def _map(run, *extra, target="hubspot", name="map.json"):
    from cleaner import export_map
    out = run.parent / name
    code = export_map.main([str(run), "--target", target, "--out", str(out), *extra])
    return code, out


def test_empty_export_fails_the_job_and_cannot_be_approved(tmp_path, monkeypatch, capsys):
    job = _job(tmp_path, monkeypatch)
    assert crm_job.main(_args(job)) != 0
    out = capsys.readouterr().out
    assert "export: FAILED" in out and "export: OK" not in out
    assert "Missing email and name: 2" in out
    assert "python -m cleaner.export_map" in out and "--target hubspot" in out
    assert "Made Up" not in out and "555" not in out
    assert not (job / "output" / "last_run.json").exists()
    assert crm_job.main([str(job), "--approve"]) != 0
    assert list((job / "deliver").iterdir()) == []


def test_exports_command_fails_on_empty_export(tmp_path, capsys):
    run = _run_folder(tmp_path, ORG_COLUMNS, ORG_ROWS)
    assert exports.main([str(run), "--target", "hubspot"]) != 0
    out = capsys.readouterr().out
    assert "export: FAILED" in out and "python -m cleaner.export_map" in out


@pytest.mark.parametrize("content", ["First Name,Email\n", "\n", ""])
def test_approve_itself_refuses_an_export_without_rows(tmp_path, content):
    job = new_job("demo", root=tmp_path / "jobs")
    run = job / "output" / "d" / "run1"
    run.mkdir(parents=True)
    (run / "export_hubspot.csv").write_text(content, encoding="utf-8")
    _csv(run / "export_hubspot_skipped.csv", ["a", "skip_reason"], [["x", "y"]])
    _csv(run / "d_errors.csv", ["_source_row", "_error_reason"], [])
    _csv(run / "merge_review.csv", ["group", "role", "_source_row", "decision"], [])
    write_marker(job, run, "hubspot")
    with pytest.raises(CleanerError, match="no data row"):
        crm_job.approve_job(job)
    assert not (job / "deliver").exists() or list((job / "deliver").iterdir()) == []


@pytest.mark.parametrize("blank, warned", [(1, False), (2, True)])
def test_skip_reasons_are_printed_and_warned_above_20_percent(tmp_path, capsys, blank, warned):
    rows = [["a@x.example"]] * (5 - blank) + [[""]] * blank
    run = _run_folder(tmp_path, ["email"], rows)
    assert exports.main([str(run), "--target", "hubspot"]) == 0
    out = capsys.readouterr().out
    assert f"Missing email and name: {blank}" in out
    assert ("WARNING" in out) is warned


def test_map_helper_suggests_only_clear_matches(tmp_path, capsys):
    columns = ["business_name", "Courriel", "telephone1", "Code Postal", "zip_code", "Internet",
               "name", "email_opt_out", "licence"]
    run = _run_folder(tmp_path, columns, [["Made Up Bakery"] + ["x"] * 4 + ["www.made-up.example"] + ["x"] * 3])
    code, out = _map(run)
    assert code == 0
    assert json.loads(out.read_text(encoding="utf-8-sig")) == {
        "business_name": "Company Name", "Courriel": "Email", "telephone1": "Phone Number",
        "Code Postal": None, "zip_code": None, "Internet": "Website URL", "name": None,
        "email_opt_out": "", "licence": None}
    printed = capsys.readouterr().out
    assert "business_name -> Company Name" in printed and "licence" in printed
    assert "more than one column" in printed and "Made Up" not in printed
    assert not list(run.glob("export_*"))  # never applied by itself


def test_map_helper_never_overwrites(tmp_path):
    run = _run_folder(tmp_path, ORG_COLUMNS, ORG_ROWS)
    (tmp_path / "map.json").write_text("mine", encoding="utf-8")
    code, out = _map(run)
    assert code != 0 and out.read_text(encoding="utf-8") == "mine"


@pytest.mark.parametrize("value", ["", "  ", False])
def test_blank_consent_entry_stops_the_export(tmp_path, value):
    run = _run_folder(tmp_path, ["email", "unsubscribed"], [["a@x.example", "yes"]])
    with pytest.raises(CleanerError):
        exports.export_run(run, "hubspot", {"unsubscribed": value})
    assert exports.export_run(run, "hubspot", {"unsubscribed": None})["exported"] == 1


@pytest.mark.parametrize("target, headers", [
    ("hubspot", ["Company name", "Phone number", "Website URL"]),
    ("salesforce", ["Account Name", "Phone", "Website"])])
def test_company_records_from_suggested_map(tmp_path, capsys, target, headers):
    rows = [["Made Up Bakery", "212-555-0101", ""], ["", "", "garage.example"],
            ["", "212-555-0103", ""], ["=Odd Co", "1;2", ""]]
    run = _run_folder(tmp_path, ORG_COLUMNS, rows)
    code, out = _map(run, "--records", "companies", target=target)
    assert code == 0
    assert exports.main([str(run), "--target", target, "--records", "companies",
                         "--map", str(out)]) == 0
    assert _rows(run / f"export_{target}.csv") == [
        headers, ["Made Up Bakery", "212-555-0101", ""], ["", "", "garage.example"]]
    printed = capsys.readouterr().out
    assert "Missing company name and website: 1" in printed
    assert "more than one value: choose one: 1" in printed


def test_failed_job_then_map_then_success_and_delivery(tmp_path, monkeypatch, capsys):
    job = _job(tmp_path, monkeypatch)
    assert crm_job.main(_args(job, "--records", "companies")) != 0
    assert "--records companies" in capsys.readouterr().out
    run = next((job / "output").rglob("*_cleaned.csv")).parent
    code, out = _map(run, "--records", "companies")
    assert code == 0
    out.write_bytes(b"\xef\xbb\xbf" + out.read_bytes())
    assert crm_job.main(_args(job, "--records", "companies", "--map", str(out))) == 0
    assert "export: OK (exported=2, skipped=0)" in capsys.readouterr().out
    assert crm_job.main([str(job), "--approve"]) == 0
    assert len(_rows(job / "deliver" / "export_hubspot.csv")) == 3
    assert (job / "deliver" / "merge_map.csv").is_file()


def test_job_that_stops_at_consent_shows_the_map_command(tmp_path, monkeypatch, capsys):
    job = _job(tmp_path, monkeypatch, ["email", "unsubscribed"], [["a@x.example", "no"]])
    assert crm_job.main(_args(job)) != 0
    out = capsys.readouterr().out
    assert "export: FAILED" in out and "python -m cleaner.export_map" in out


def test_account_name_counts_as_a_contact_company(tmp_path):
    run = _run_folder(tmp_path, ["last_name", "org"], [["Lee", "Made Up Co"]])
    res = exports.export_run(run, "salesforce", {"org": "Account Name"})
    assert res["exported"] == 1 and res["reasons"] == {}
