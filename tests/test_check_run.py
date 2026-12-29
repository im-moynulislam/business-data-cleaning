"""Tests for cleaner.check_run."""

import csv
import shutil
from pathlib import Path

import pandas as pd

from cleaner.check_run import check_run, main
from cleaner.pipeline import clean_file


def _write_csv(path, headers, rows):
    """Write a UTF-8 with BOM CSV file for test fixtures."""
    with Path(path).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def _read_df(path):
    """Read a CSV file strictly as text."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def _write_df(path, df):
    """Save a DataFrame back to UTF-8 with BOM CSV."""
    df.to_csv(path, index=False, encoding="utf-8-sig")


def _make_sample_run(tmp_path, with_aliases=False):
    """Create a small valid run using clean_file and return (input_path, settings, folder)."""
    src = tmp_path / "input.csv"
    headers = ["ID", "Name", "Email", "Amount"] if with_aliases else ["lead_id", "name", "email", "amount"]
    _write_csv(
        src,
        headers,
        [
            ["1", "alice smith", "ALICE@EXAMPLE.COM", "364000"],
            ["2", "bob jones", "not-an-email", "100"],
            ["", "cara lee", "cara@example.com", "200"],
        ],
    )
    settings = {
        "columns": {
            "lead_id": {"type": "text", "missing": "reject", "duplicate": "ignore",
                        **({"aliases": ["ID"]} if with_aliases else {})},
            "name": {"case": "name", **({"aliases": ["Name"]} if with_aliases else {})},
            "email": {"type": "email", "case": "lower", "invalid": "review",
                      **({"aliases": ["Email"]} if with_aliases else {})},
            "amount": {"type": "number", **({"aliases": ["Amount"]} if with_aliases else {})},
        }
    }
    result = clean_file(src, settings, "demo", output_folder=tmp_path / "out")
    return src, settings, Path(result["folder"])


def _copy_run(folder, dest):
    """Copy a run folder so tests can damage copies without touching the original."""
    shutil.copytree(folder, dest)
    return dest


def test_clean_run_and_aliases_pass(tmp_path):
    """A valid run (with or without column aliases) reports no problems."""
    for idx, use_aliases in enumerate((False, True)):
        (tmp_path / f"case_{idx}").mkdir()
        src, settings, folder = _make_sample_run(tmp_path / f"case_{idx}", with_aliases=use_aliases)
        assert check_run(src, settings, folder) == []


def test_delete_row_reported(tmp_path):
    """Deleting a row from cleaned is caught by both counts and missing-row checks."""
    src, settings, folder = _make_sample_run(tmp_path)
    bad = _copy_run(folder, tmp_path / "bad_delete")
    cleaned_path = next(bad.glob("*_cleaned.csv"))
    df = _read_df(cleaned_path)
    _write_df(cleaned_path, df.iloc[1:])

    problems = check_run(src, settings, bad)
    assert any("Count mismatch" in p for p in problems)
    assert any("missing from cleaned, review, and errors" in p for p in problems)


def test_duplicate_row_reported(tmp_path):
    """Duplicating a row in cleaned is caught by row uniqueness checks."""
    src, settings, folder = _make_sample_run(tmp_path)
    bad = _copy_run(folder, tmp_path / "bad_dup")
    cleaned_path = next(bad.glob("*_cleaned.csv"))
    df = _read_df(cleaned_path)
    _write_df(cleaned_path, pd.concat([df, df.iloc[[0]]], ignore_index=True))

    problems = check_run(src, settings, bad)
    assert any("appears 2 times" in p for p in problems)


def test_change_cell_without_change_entry_reported(tmp_path):
    """Altering a cleaned cell without updating changes is reported without leaking values."""
    src, settings, folder = _make_sample_run(tmp_path)
    bad = _copy_run(folder, tmp_path / "bad_cell")
    cleaned_path = next(bad.glob("*_cleaned.csv"))
    df = _read_df(cleaned_path)
    df.loc[0, "amount"] = "SECRET_999999"
    _write_df(cleaned_path, df)

    problems = check_run(src, settings, bad)
    assert any("amount" in p and ("without change entry" in p or "new_value differs" in p) for p in problems)
    assert all("SECRET_999999" not in p for p in problems)


def test_delete_change_entry_reported(tmp_path):
    """Removing a change log entry leaves a changed cell unexplained."""
    src, settings, folder = _make_sample_run(tmp_path)
    bad = _copy_run(folder, tmp_path / "bad_change")
    changes_path = next(bad.glob("*_changes.csv"))
    df = _read_df(changes_path)
    _write_df(changes_path, df.iloc[1:])

    problems = check_run(src, settings, bad)
    assert any("without change entry" in p for p in problems)


def test_edit_errors_value_reported_without_leak(tmp_path):
    """Editing a cell in errors is caught without printing either value."""
    src, settings, folder = _make_sample_run(tmp_path)
    bad = _copy_run(folder, tmp_path / "bad_err")
    errors_path = next(bad.glob("*_errors.csv"))
    df = _read_df(errors_path)
    df.loc[0, "name"] = "TAMPERED_SECRET"
    _write_df(errors_path, df)

    problems = check_run(src, settings, bad)
    assert any("errors value differs from input" in p and "name" in p for p in problems)
    assert all("TAMPERED_SECRET" not in p for p in problems)


def test_orphan_change_entry_and_cli_exit_code(tmp_path, capsys):
    """A change pointing to an error row fails and CLI exits with code 1."""
    src, settings, folder = _make_sample_run(tmp_path)
    settings_path = tmp_path / "settings.json"
    import json
    settings_path.write_text(json.dumps(settings), encoding="utf-8")

    assert main([str(src), str(folder), "--settings", str(settings_path)]) == 0
    assert "OK:" in capsys.readouterr().out

    bad = _copy_run(folder, tmp_path / "bad_orphan")
    changes_path = next(bad.glob("*_changes.csv"))
    df = _read_df(changes_path)
    extra = pd.DataFrame([{"source_row": "99", "record_id": "", "column": "name",
                           "old_value": "a", "new_value": "b", "action": "fix", "applied_to": "Cleaned file"}])
    _write_df(changes_path, pd.concat([df, extra], ignore_index=True))

    assert main([str(src), str(bad), "--settings", str(settings_path)]) == 1
    out = capsys.readouterr().out
    assert "Row 99" in out
    assert "not in cleaned or review" in out


def test_merge_review_file_and_bom_settings_are_accepted(tmp_path):
    """merge_review.csv in the run folder and a BOM settings file cause no problem."""
    import json
    src, settings, folder = _make_sample_run(tmp_path)
    _write_csv(folder / "merge_review.csv", ["group"], [])
    path = tmp_path / "bom.json"
    path.write_text(json.dumps(settings), encoding="utf-8-sig")
    assert main([str(src), str(folder), "--settings", str(path)]) == 0
