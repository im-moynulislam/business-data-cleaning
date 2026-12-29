"""Tests for cleaner.client_report using synthetic data and tmp_path only."""

import csv
import os
import subprocess
import sys
from pathlib import Path

from cleaner.client_report import build_client_report, categorise_text, main

ENCODING = "utf-8-sig"


def _write_csv(path, headers, rows):
    """Write a small CSV file using UTF-8 with BOM and newline=''."""
    with path.open("w", encoding=ENCODING, newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerows(rows)


def _make_run(folder, prefix="demo", cleaned=(), review=(), errors=(), changes=(), summary_rows=None):
    """Create the minimal five CSV files expected in a RowMend run folder."""
    folder.mkdir(parents=True, exist_ok=True)
    _write_csv(folder / f"{prefix}_cleaned.csv", ["_source_row", "name", "email", "_flags"], cleaned)
    _write_csv(
        folder / f"{prefix}_review.csv",
        ["_source_row", "name", "email", "_review_reason"],
        review,
    )
    _write_csv(
        folder / f"{prefix}_errors.csv",
        ["_source_row", "name", "email", "_error_reason"],
        errors,
    )
    _write_csv(
        folder / f"{prefix}_changes.csv",
        ["source_row", "record_id", "column", "old_value", "new_value", "action", "applied_to"],
        changes,
    )
    if summary_rows is None:
        total = len(cleaned) + len(review) + len(errors)
        summary_rows = [[prefix, str(total), str(len(cleaned)), str(len(review)), str(len(errors))]]
    _write_csv(
        folder / f"{prefix}_summary.csv",
        ["Client", "Rows Read", "Cleaned Records", "Needs Review", "Rejected Records"],
        summary_rows,
    )


def test_privacy_markers_never_appear_in_html(tmp_path):
    """Unusual markers in data cells, reasons, and actions must not appear in the report."""
    markers = [
        "ZZ_CLEAN_NAME_901", "zz_clean@example.invalid", "ZZ_FLAG_902",
        "ZZ_REV_NAME_903", "zz_rev@example.invalid", "ZZ_ERR_NAME_904",
        "zz_err@example.invalid", "ZZ_REC_ID_905", "ZZ_OLD_VAL_906",
        "ZZ_NEW_VAL_907", "ZZ_DIFF_A_908", "ZZ_DIFF_B_909",
        "ZZ_SPELL_OLD_910", "ZZ_SPELL_NEW_911", "ZZ_WEIRD_ACT_912",
        "ZZ_WEIRD_REV_913", "ZZ_WEIRD_ERR_914", "ZZ_DUP_COL_915",
    ]
    run_dir = tmp_path / "client run — café"
    _make_run(
        run_dir,
        cleaned=[["2", "ZZ_CLEAN_NAME_901", "zz_clean@example.invalid", "ZZ_FLAG_902"]],
        review=[[
            "3", "ZZ_REV_NAME_903", "zz_rev@example.invalid",
            "Merged rows 48; the values differ: name: 'ZZ_DIFF_A_908' vs 'ZZ_DIFF_B_909' (row 48); "
            "ZZ_WEIRD_REV_913 custom secret",
        ]],
        errors=[[
            "4", "ZZ_ERR_NAME_904", "zz_err@example.invalid",
            "Merged into row 2 (same ZZ_DUP_COL_915); ZZ_WEIRD_ERR_914 bad row",
        ]],
        changes=[
            [
                "2", "ZZ_REC_ID_905", "lead_source", "ZZ_OLD_VAL_906", "ZZ_NEW_VAL_907",
                "changed to the usual spelling: ZZ_SPELL_OLD_910 -> ZZ_SPELL_NEW_911",
                "Cleaned file",
            ],
            [
                "2", "ZZ_REC_ID_905", "phone", "ZZ_OLD_VAL_906", "ZZ_NEW_VAL_907",
                "ZZ_WEIRD_ACT_912 leaked text",
                "Cleaned file",
            ],
        ],
    )

    out_path = build_client_report(run_dir, client_name="Acme <Trading> & Co", report_date="2026-12-29")
    html_text = out_path.read_text(encoding="utf-8")

    for marker in markers:
        assert marker not in html_text, f"Leaked marker into HTML: {marker}"
    assert "other" in html_text
    assert "<script" not in html_text.lower()
    assert "href=" not in html_text.lower()
    assert "src=" not in html_text.lower()
    assert "Acme &lt;Trading&gt; &amp; Co" in html_text
    assert "1 clean + 1 to review + 1 rejected = 3 (matches 3 rows received)." in html_text
    assert "Duplicates merged" in html_text
    assert "2026-12-29" in html_text


def test_column_name_html_escaped(tmp_path):
    """Column names containing HTML characters must be escaped safely."""
    run_dir = tmp_path / "escape_test"
    _make_run(
        run_dir,
        changes=[["2", "1", "<img src=x onerror=alert(1)>", "a", "b", "name written with proper capitals", "Cleaned file"]],
    )
    html_text = build_client_report(run_dir).read_text(encoding="utf-8")
    assert "<img" not in html_text
    assert "&lt;img src=x onerror=alert(1)&gt;" in html_text


def test_empty_files_work(tmp_path):
    """Header-only empty run CSVs should produce a valid report with zero counts."""
    run_dir = tmp_path / "empty_run"
    _make_run(run_dir, summary_rows=[])
    out_path = build_client_report(run_dir, client_name="Empty Co", report_date="2026-12-29")
    html_text = out_path.read_text(encoding="utf-8")
    assert "Empty Co" in html_text
    assert "0 clean + 0 to review + 0 rejected = 0 (matches 0 rows received)." in html_text
    assert "No changes recorded." in html_text
    assert "No rows need review." in html_text
    assert "No rows were rejected." in html_text


def test_categorise_text_and_cli_prints_no_values(tmp_path, capsys):
    """Unknown strings collapse to 'other' and CLI output only prints the path."""
    assert categorise_text("changed to the usual spelling: foo -> Foo") == "Standardised spelling"
    assert categorise_text("the values differ: name: 'Alice' vs 'Bob' (row 12)") == "Conflicting values across duplicates"
    assert categorise_text("Merged into row 12 (same email)") == "Merged into another record"
    assert categorise_text("something totally unknown with SECRET123") == "other"

    run_dir = tmp_path / "cli_run"
    _make_run(run_dir, cleaned=[["2", "PRIVATE_NAME_XYZ", "private@example.invalid", ""]])
    exit_code = main([str(run_dir), "--name", "Client X"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert (run_dir / "client_report.html").is_file()
    assert "PRIVATE_NAME_XYZ" not in captured.out
    assert "private@example.invalid" not in captured.out


def test_cli_module_invocation(tmp_path):
    """python -m cleaner.client_report works end to end without errors."""
    run_dir = tmp_path / "mod_run"
    _make_run(run_dir, cleaned=[["2", "Ada", "ada@example.invalid", ""]])
    env = os.environ.copy()
    src_dir = Path(__file__).resolve().parents[1] / "src"
    env["PYTHONPATH"] = str(src_dir)
    proc = subprocess.run(
        [sys.executable, "-m", "cleaner.client_report", str(run_dir), "--name", "Mod Client"],
        capture_output=True,
        text=True,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    assert (run_dir / "client_report.html").is_file()


def test_real_texts_have_categories():
    """Texts the program really writes must not all end up as 'other'."""
    from cleaner.report_categories import categorise_text
    for text in ("trimmed spaces", "removed commas / currency symbol", "converted to lowercase",
                 "1.5k written as 1500", "Missing phone", "job_title: 'a' vs 'b' (row 4)"):
        assert categorise_text(text) != "other"
