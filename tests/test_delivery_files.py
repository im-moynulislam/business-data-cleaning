"""Tests for merge_map.py, HubSpot splitting in exports.py, and crm_job delivery."""

import csv

import pandas as pd
import pytest

from cleaner import crm_job, exports
from cleaner.errors import CleanerError
from cleaner.jobs import add_files, new_job
from cleaner.merge_map import COLUMNS, build_merge_map, main as merge_map_main

ENC = "utf-8-sig"


def _write_csv(path, headers, rows, encoding=ENC):
    with path.open("w", encoding=encoding, newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerows(rows)


def _read_text_csv(path, encoding=ENC):
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding=encoding)


def test_merge_map_chains_kept_in_and_no_client_values(tmp_path, capsys):
    run = tmp_path / "run ä"
    run.mkdir()
    _write_csv(run / "c_cleaned.csv", ["_source_row", "name", "_flags"], [["2", "সারা", ""]])
    _write_csv(run / "c_review.csv", ["_source_row", "name", "_review_reason"], [["10", "জো", "check"]])
    _write_csv(
        run / "c_errors.csv",
        ["_source_row", "name", "_error_reason"],
        [
            ["5", "সারা ২", "Merged into row 2 (same email)"],
            ["8", "সারা ৩", "Merged into row 5 (same phone); extra note"],
            ["12", "জো ২", "Merged into row 10 (same name)"],
            ["15", "বাদ", "Invalid email"],
        ],
    )
    assert merge_map_main([str(run)]) == 0
    out = capsys.readouterr().out
    assert "Wrote 3 row(s)" in out
    assert "সারা" not in out and "জো" not in out

    df = _read_text_csv(run / "merge_map.csv")
    assert tuple(df.columns) == COLUMNS
    assert df.values.tolist() == [
        ["5", "2", "email", "cleaned"],
        ["8", "2", "phone", "cleaned"],
        ["12", "10", "name", "review"],
    ]
    raw = (run / "merge_map.csv").read_text(encoding=ENC)
    assert "সারা" not in raw and "জো" not in raw and "বাদ" not in raw


def test_merge_map_no_merges_header_only(tmp_path):
    run = tmp_path / "empty_merges"
    run.mkdir()
    _write_csv(run / "c_cleaned.csv", ["_source_row", "name", "_flags"], [["2", "Ada", ""]])
    _write_csv(run / "c_review.csv", ["_source_row", "name", "_review_reason"], [])
    _write_csv(run / "c_errors.csv", ["_source_row", "name", "_error_reason"], [["3", "Bad", "Missing email"]])
    out_path, count = build_merge_map(run)
    assert count == 0
    df = _read_text_csv(out_path)
    assert tuple(df.columns) == COLUMNS and len(df) == 0


def test_hubspot_split_by_rows_and_stale_cleanup(tmp_path, monkeypatch, capsys):
    run = tmp_path / "hs_rows"
    run.mkdir()
    stale = run / "export_hubspot_part99.csv"
    stale.write_text("old", encoding="utf-8")
    (run / "export_hubspot.csv").write_text("old", encoding="utf-8")
    _write_csv(
        run / "c_cleaned.csv",
        ["_source_row", "first_name", "email", "_flags"],
        [[str(i), f"Name{i}", f"n{i}@example.invalid", ""] for i in range(2, 7)],
    )
    monkeypatch.setattr(exports, "HUBSPOT_MAX_ROWS", 2)
    res = exports.export_run(run, "hubspot")
    out = capsys.readouterr().out
    assert "split into 3 parts" in out
    assert not stale.exists()
    assert not (run / "export_hubspot.csv").exists()
    assert res["parts"] == 3

    seen = []
    for p in res["export_paths"]:
        df = _read_text_csv(p, encoding="utf-8")
        assert list(df.columns) == ["First Name", "Email"]
        assert len(df) <= 2
        seen.extend(df["Email"].tolist())
    assert seen == [f"n{i}@example.invalid" for i in range(2, 7)]


def test_hubspot_split_by_utf8_bytes_not_chars(tmp_path, monkeypatch):
    run = tmp_path / "hs_bytes"
    run.mkdir()
    rows = [[str(i), "বাংলানাম", f"u{i}@example.invalid", ""] for i in range(2, 6)]
    _write_csv(run / "c_cleaned.csv", ["_source_row", "first_name", "email", "_flags"], rows)
    monkeypatch.setattr(exports, "HUBSPOT_MAX_BYTES", 90)
    res = exports.export_run(run, "hubspot")
    assert res["parts"] >= 2
    assert not (run / "export_hubspot.csv").exists()
    seen = []
    for p in res["export_paths"]:
        assert p.stat().st_size <= 90
        df = _read_text_csv(p, encoding="utf-8")
        assert list(df.columns) == ["First Name", "Email"]
        seen.extend(df["Email"].tolist())
    assert seen == [f"u{i}@example.invalid" for i in range(2, 6)]


def test_salesforce_not_split_by_hubspot_limits(tmp_path, monkeypatch):
    run = tmp_path / "sf"
    run.mkdir()
    _write_csv(
        run / "c_cleaned.csv",
        ["_source_row", "last_name", "company", "_flags"],
        [[str(i), f"L{i}", f"C{i}", ""] for i in range(2, 5)],
    )
    monkeypatch.setattr(exports, "HUBSPOT_MAX_ROWS", 1)
    res = exports.export_run(run, "salesforce")
    assert res["parts"] == 1 and res["export_path"].name == "export_salesforce.csv"


def test_crm_job_delivers_merge_map_and_split_parts_not_merge_review(tmp_path, monkeypatch):
    job = new_job("Demo Co", root=tmp_path / "jobs")
    src = tmp_path / "leads.csv"
    _write_csv(
        src,
        ["first_name", "last_name", "email", "company"],
        [
            ["Ada", "Lovelace", "ada@example.invalid", "Engine Co"],
            ["Grace", "Hopper", "grace@example.invalid", "Compiler Co"],
            ["Alan", "Turing", "alan@example.invalid", "Enigma Co"],
        ],
    )
    add_files(job, [src])
    settings = {
        "columns": {
            "first_name": {"type": "text", "required": False},
            "last_name": {"type": "text", "required": True},
            "email": {"type": "email", "required": False},
            "company": {"type": "text", "required": True},
        }
    }
    monkeypatch.setattr(crm_job, "load_client", lambda name: settings)
    monkeypatch.setattr(exports, "HUBSPOT_MAX_ROWS", 2)
    assert crm_job.main([str(job), "--client", "demo_co", "--target", "hubspot"]) == 0
    assert crm_job.main([str(job), "--approve"]) == 0

    delivered = {p.name for p in (job / "deliver").iterdir()}
    assert "merge_map.csv" in delivered
    assert "export_hubspot_part1.csv" in delivered
    assert "export_hubspot_part2.csv" in delivered
    assert "export_hubspot.csv" not in delivered
    assert "merge_review.csv" not in delivered
    monkeypatch.setattr(exports, "HUBSPOT_MAX_BYTES", 100)
    with pytest.raises(CleanerError):
        exports._write_hubspot_exports(tmp_path, ["A", "B"], [["x" * 200, "y"]])
