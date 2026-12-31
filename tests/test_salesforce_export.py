"""Salesforce export: checkbox values, state without country, --country, Contact field names.
All rows are made up."""

import csv
import json

import pytest

from cleaner import crm_job, export_map, exports, jobs, paths
from cleaner.errors import CleanerError


def _run(tmp_path, columns, rows, name="run é folder"):
    run = tmp_path / name
    run.mkdir()
    with (run / "c_cleaned.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["_source_row", *columns, "_flags"])
        writer.writerows([[str(i + 2), *row, ""] for i, row in enumerate(rows)])
    return run


def _read(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _people(tmp_path, column, values):
    rows = [["Lee", "Made Up Co", value] for value in values]
    return _run(tmp_path, ["last_name", "company", column], rows)


@pytest.mark.parametrize("column, header, values, expected", [
    ("désabonné", "Email Opt Out", ["oui", "Non", "TRUE", "0"], ["TRUE", "FALSE", "TRUE", "FALSE"]),
    ("do_not_call", "Do Not Call", ["yes", "no"], ["TRUE", "FALSE"]),
    ("subscribed", "Email Opt Out", ["yes", "no", "unsubscribed"], ["FALSE", "TRUE", "TRUE"]),
])
def test_checkbox_is_true_or_false_in_the_right_direction(tmp_path, column, header, values, expected):
    run = _people(tmp_path, column, values)
    res = exports.export_run(run, "salesforce", {column: header})
    assert [r[header] for r in _read(res["export_path"])] == expected


def test_unclear_is_skipped_empty_stays_empty_and_direction_is_printed(tmp_path, capsys):
    run = _people(tmp_path, "subscribed", ["maybe", "", "  ", "yes"])
    mapping = tmp_path / "map.json"
    mapping.write_text(json.dumps({"subscribed": "Email Opt Out"}), encoding="utf-8")
    assert exports.main([str(run), "--target", "salesforce", "--map", str(mapping)]) == 0
    assert [r["Email Opt Out"].strip() for r in _read(run / "export_salesforce.csv")] == ["", "", "FALSE"]
    skipped = _read(run / "export_salesforce_skipped.csv")
    assert [r["subscribed"] for r in skipped] == ["maybe"]
    assert "Email Opt Out" in skipped[0]["skip_reason"]
    out = capsys.readouterr().out
    assert "subscribed -> Email Opt Out: read as a consent column" in out
    assert "Rows with an empty Email Opt Out / Do Not Call value: 2" in out
    assert "maybe" not in out


@pytest.mark.parametrize("column", ["mailing_flag", "no consent"])
def test_unknown_direction_stops_the_export(tmp_path, column):
    run = _people(tmp_path, column, ["yes"])
    with pytest.raises(CleanerError, match="direction"):
        exports.export_run(run, "salesforce", {column: "Email Opt Out"})
    assert not (run / "export_salesforce.csv").exists()


def test_contacts_and_companies_use_their_own_field_names(tmp_path):
    columns = ["last_name", "company", "address", "city", "state", "postal_code", "country"]
    run = _run(tmp_path, columns, [["Lee", "Made Up Co", "1 A St", "Town", "QC", "H0H", "Canada"]])
    contact = _read(exports.export_run(run, "salesforce")["export_path"])[0]
    assert list(contact) == ["Last Name", "Account Name", "Mailing Street", "Mailing City",
                             "Mailing State/Province", "Mailing Zip/Postal Code", "Mailing Country"]
    company = _read(exports.export_run(run, "salesforce", records="companies")["export_path"])[0]
    assert "Billing State/Province" in company and "Account Name" in company
    suggested, _ = export_map.suggest_map(columns, "salesforce")
    assert [suggested[c] for c in columns] == list(contact)


def test_state_without_country_is_left_empty_and_counted(tmp_path, capsys):
    run = _run(tmp_path, ["company", "state", "country"],
               [["A Co", "QC", ""], ["B Co", "ON", "Canada"], ["C Co", "", ""]])
    assert exports.main([str(run), "--target", "salesforce", "--records", "companies"]) == 0
    assert [r["Billing State/Province"] for r in _read(run / "export_salesforce.csv")] == ["", "ON", ""]
    assert [r["state"] for r in _read(run / "c_cleaned.csv")] == ["QC", "ON", ""]
    assert "State left empty because the row has no country: 1" in capsys.readouterr().out


def test_country_option_fills_only_empty_countries(tmp_path, capsys):
    run = _run(tmp_path, ["company", "state", "country"], [["A Co", "QC", ""], ["B Co", "NY", "USA"]])
    args = [str(run), "--target", "salesforce", "--records", "companies", "--country", "Canada"]
    assert exports.main(args) == 0
    rows = _read(run / "export_salesforce.csv")
    assert [(r["Billing State/Province"], r["Billing Country"]) for r in rows] == [("QC", "Canada"), ("NY", "USA")]
    assert "Country filled with your --country value: 1" in capsys.readouterr().out


def test_country_option_adds_the_column_when_the_file_has_none(tmp_path):
    run = _run(tmp_path, ["last_name", "company", "state"], [["Lee", "A Co", "QC"]])
    res = exports.export_run(run, "salesforce", country="Canada")
    row = _read(res["export_path"])[0]
    assert (row["Mailing State/Province"], row["Mailing Country"]) == ("QC", "Canada")


def test_country_is_refused_for_hubspot_and_hubspot_values_are_unchanged(tmp_path, capsys):
    run = _run(tmp_path, ["email", "state", "unsubscribed"], [["a@x.example", "QC", "oui"]])
    assert exports.main([str(run), "--target", "hubspot", "--country", "Canada"]) == 1
    assert "--country" in capsys.readouterr().err
    res = exports.export_run(run, "hubspot", {"unsubscribed": "Email Opt Out"})
    assert list(_read(res["export_path"])[0].values()) == ["a@x.example", "QC", "oui"]


def _job(tmp_path, monkeypatch, columns_settings):
    monkeypatch.setattr(paths, "CLIENTS_DIR", tmp_path / "clients")
    (tmp_path / "clients").mkdir()
    settings = {"columns": columns_settings}
    (tmp_path / "clients" / "made_up.json").write_text(json.dumps(settings), encoding="utf-8")
    source = tmp_path / "list.csv"
    source.write_text("last_name,company,state,subscribed\nLee,A Co,QC,no\n", encoding="utf-8")
    job = jobs.new_job("made up", root=tmp_path / "jobs")
    jobs.add_files(job, [source])
    mapping = tmp_path / "map.json"
    mapping.write_text(json.dumps({"subscribed": "Email Opt Out"}), encoding="utf-8")
    return [str(job), "--client", "made_up", "--target", "salesforce", "--map", str(mapping)], job


def test_crm_job_takes_country(tmp_path, monkeypatch, capsys):
    args, job = _job(tmp_path, monkeypatch, {"subscribed": {}})
    assert crm_job.main([*args, "--country", "Canada"]) == 0
    row = _read(next(job.rglob("export_salesforce.csv")))[0]
    assert (row["Email Opt Out"], row["Mailing Country"]) == ("TRUE", "Canada")
    assert "read as a consent column" in capsys.readouterr().out


def test_crm_job_stops_when_settings_contradict_the_column_name(tmp_path, monkeypatch, capsys):
    args, job = _job(tmp_path, monkeypatch, {"subscribed": {"merge_wins": "yes"}})
    assert crm_job.main(args) != 0
    assert "direction" in capsys.readouterr().err
    assert not list(job.rglob("export_salesforce.csv"))
