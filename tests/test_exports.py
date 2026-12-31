"""Tests for cleaner.exports."""

import csv
import json
from pathlib import Path

import pytest

from cleaner.errors import CleanerError
from cleaner.exports import export_run, main


def _write_csv(path, headers, rows):
    """Write a UTF-8 with BOM CSV file matching RowMend run output."""
    with Path(path).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def _read_plain_utf8(path):
    """Verify file has NO UTF-8 BOM and return parsed CSV rows."""
    raw_bytes = Path(path).read_bytes()
    assert not raw_bytes.startswith(b"\xef\xbb\xbf")
    with Path(path).open("r", encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def test_hubspot_export_skips_missing_and_ignores_review_errors(tmp_path, capsys):
    """HubSpot export reads only *_cleaned.csv, keeps phones/zips as text, skips rows missing email+name."""
    run = tmp_path / "run folder ä"
    run.mkdir()
    _write_csv(
        run / "c_cleaned.csv",
        ["_source_row", "first_name", "last_name", "email", "phone", "postal_code", "company", "extra_col", "_flags"],
        [
            ["1", "Alice", "Smith", "alice@example.com", "+1 555 123 4567", "02138", "Acme", "ignored", ""],
            ["2", "", "", "onlyemail@example.com", "+44 20 7946 0958", "00123", "", "ignored", ""],
            ["3", "", "", "", "+1 555 000 0000", "10001", "No Contact Info", "ignored", ""],
        ],
    )
    _write_csv(run / "c_review.csv", ["_source_row", "first_name", "last_name", "email"], [["4", "Rev", "Row", "r@e.com"]])
    _write_csv(run / "c_errors.csv", ["_source_row", "first_name", "last_name", "email"], [["5", "Err", "Row", "e@e.com"]])

    assert main([str(run), "--target", "hubspot"]) == 0
    out = capsys.readouterr().out
    assert "Exported 2 row(s), skipped 1 row(s) (total 3)" in out
    assert "extra_col" in out
    assert "Rev" not in out and "Err" not in out

    rows = _read_plain_utf8(run / "export_hubspot.csv")
    assert rows[0] == ["First Name", "Last Name", "Email", "Phone Number", "Postal Code", "Company Name"]
    assert rows[1] == ["Alice", "Smith", "alice@example.com", "+1 555 123 4567", "02138", "Acme"]
    assert rows[2][4] == "00123"
    assert len(rows) == 3

    skipped = _read_plain_utf8(run / "export_hubspot_skipped.csv")
    assert len(skipped) == 2
    assert skipped[1][-1] == "Missing email and name"


def test_salesforce_export_requires_last_name_and_company(tmp_path):
    """Salesforce export requires both last_name and company."""
    run = tmp_path / "sf"
    run.mkdir()
    _write_csv(
        run / "s_cleaned.csv",
        ["_source_row", "first_name", "last_name", "company", "email", "lead_source", "lead_status", "_flags"],
        [
            ["1", "Bob", "Jones", "Beta LLC", "bob@example.com", "Web", "New", ""],
            ["2", "NoCo", "Lee", "", "lee@example.com", "Web", "New", ""],
            ["3", "NoLast", "", "Gamma", "g@example.com", "Web", "New", ""],
        ],
    )
    res = export_run(run, "salesforce")
    assert res["total"] == 3
    assert res["exported"] == 1
    assert res["skipped"] == 2

    rows = _read_plain_utf8(res["export_path"])
    assert rows[0] == ["First Name", "Last Name", "Account Name", "Email", "Lead Source", "Lead Status"]
    assert rows[1] == ["Bob", "Jones", "Beta LLC", "bob@example.com", "Web", "New"]
    skipped = _read_plain_utf8(res["skipped_path"])
    assert "company" in skipped[1][-1]
    assert "last_name" in skipped[2][-1]


def test_unmapped_consent_column_stops_until_mapped_or_null(tmp_path):
    """Consent/suppression columns must not be dropped silently."""
    run = tmp_path / "consent"
    run.mkdir()
    _write_csv(
        run / "x_cleaned.csv",
        ["_source_row", "email", "unsubscribed", "_flags"],
        [["1", "a@example.com", "yes", ""]],
    )
    with pytest.raises(CleanerError, match="unsubscribed"):
        export_run(run, "hubspot")

    # Mapping to null explicitly allows omitting it.
    res = export_run(run, "hubspot", custom_map={"unsubscribed": None})
    assert res["exported"] == 1
    assert "unsubscribed" in res["dropped_columns"]

    # Mapping to a header includes it.
    res2 = export_run(run, "hubspot", custom_map={"unsubscribed": "Opted Out"})
    rows = _read_plain_utf8(res2["export_path"])
    assert "Opted Out" in rows[0]


def test_formula_protection_and_custom_map_file(tmp_path, capsys):
    """Formula-like cells get a leading apostrophe and the count is printed."""
    run = tmp_path / "formula"
    run.mkdir()
    _write_csv(
        run / "f_cleaned.csv",
        ["_source_row", "first_name", "email", "phone", "company", "_flags"],
        [["1", "=SUM(A1)", "@bad", "+1 555 222 3333", "+cmd|calc", ""]],
    )
    map_file = tmp_path / "map.json"
    map_file.write_text(json.dumps({"company": "Org Name"}), encoding="utf-8")

    assert main([str(run), "--target", "hubspot", "--map", str(map_file)]) == 0
    out = capsys.readouterr().out
    assert "Formula-safe cells prefixed with apostrophe: 3" in out

    rows = _read_plain_utf8(run / "export_hubspot.csv")
    assert rows[0] == ["First Name", "Email", "Phone Number", "Org Name"]
    assert rows[1] == ["'=SUM(A1)", "'@bad", "+1 555 222 3333", "'+cmd|calc"]


def test_phone_extension_and_bom_map_file(tmp_path):
    """A phone with an extension gets no apostrophe; a BOM map file is accepted."""
    _write_csv(tmp_path / "e_cleaned.csv", ["_source_row", "email", "phone"],
               [["1", "a@example.com", "+15551234567;ext=12"]])
    map_file = tmp_path / "map.json"
    map_file.write_text("{}", encoding="utf-8-sig")
    assert main([str(tmp_path), "--target", "hubspot", "--map", str(map_file)]) == 0
    assert _read_plain_utf8(tmp_path / "export_hubspot.csv")[1][1] == "+15551234567;ext=12"
