"""End-to-end tests for the three synthetic CRM practice datasets."""

import importlib.util
import json
from pathlib import Path

import pandas as pd

from cleaner.check_run import check_run
from cleaner.exports import export_run
from cleaner.pipeline import clean_file

ROOT = Path(__file__).resolve().parents[1]
PRACTICE_DIR = ROOT / "samples" / "practice"
ENCODING = "utf-8-sig"


def _load_generator():
    spec = importlib.util.spec_from_file_location("make_practice", PRACTICE_DIR / "make_practice.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_settings(name):
    return json.loads((PRACTICE_DIR / name).read_text(encoding="utf-8"))


def _read_csv(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding=ENCODING)


def _run_and_verify_common(input_path, settings_name, label, tmp_path, custom_map=None):
    expected_rows = 300
    settings = _load_settings(settings_name)
    out_root = tmp_path / f"out_{label}"
    result = clean_file(input_path, settings, label, output_folder=out_root)
    run_folder = Path(result["folder"])

    cleaned = _read_csv(run_folder / f"{label}_cleaned.csv")
    review = _read_csv(run_folder / f"{label}_review.csv")
    errors = _read_csv(run_folder / f"{label}_errors.csv")
    summary = _read_csv(run_folder / f"{label}_summary.csv")

    assert len(cleaned) + len(review) + len(errors) == expected_rows
    assert int(summary.iloc[0]["Rows Read"]) == expected_rows
    assert check_run(input_path, settings, run_folder) == []

    exp = export_run(run_folder, "hubspot", custom_map)
    assert Path(exp["export_path"]).is_file()
    return cleaned, review, errors, run_folder


def test_practice_a_us_tradeshow(tmp_path):
    """Dataset A: title lines skipped, duplicate merged (yes wins), review/reject rows placed."""
    data = _load_generator().generate_all(tmp_path / "inputs")["a"]
    cleaned, review, errors, _ = _run_and_verify_common(data, "settings_a.json", "prac_a", tmp_path,
                                                        {"unsubscribed": "Unsubscribed"})

    err_by_row = dict(zip(errors["_source_row"], errors["_error_reason"]))
    assert "7" in err_by_row  # missing lead_id
    merged_rows = [r for r, reason in err_by_row.items() if "Merged into row" in reason]
    assert merged_rows and merged_rows[0] in ("4", "5")

    rev_rows = set(review["_source_row"])
    assert "6" in rev_rows  # invalid email
    assert "8" in rev_rows  # invalid phone

    kept = pd.concat([cleaned, review], ignore_index=True)
    ada = kept[kept["lead_id"].isin(("US-0001", "US-0002"))]
    assert len(ada) == 1
    assert ada.iloc[0]["unsubscribed"].strip().lower() == "yes"


def test_practice_b_european_export(tmp_path):
    """Dataset B: semicolon cp1252, German countries to ISO2, dd/mm/yyyy dates, planted errors."""
    data = _load_generator().generate_all(tmp_path / "inputs")["b"]
    cleaned, review, errors, _ = _run_and_verify_common(data, "settings_b.json", "prac_b", tmp_path)

    assert "2" in set(errors["_source_row"])  # missing lead_id
    rev_rows = set(review["_source_row"])
    assert "3" in rev_rows  # disposable email
    assert "4" in rev_rows  # unknown country Atlantis

    assert any(c in ("DE", "AT", "CH", "FR", "ES") for c in cleaned["country"])
    assert all(d == "" or (len(d) == 10 and d[4] == "-" and d[7] == "-") for d in cleaned["created_date"])


def test_practice_c_excel_crm(tmp_path):
    """Dataset C: merged headers, dropped total row, restored leading zero, formula-safe export."""
    data = _load_generator().generate_all(tmp_path / "inputs")["c"]
    cleaned, review, errors, run_folder = _run_and_verify_common(data, "settings_c.json", "prac_c", tmp_path,
                                                               {"notes": "Notes"})

    assert "5" in set(errors["_source_row"])  # missing lead_id
    assert "6" in set(review["_source_row"])  # invalid email

    row3 = cleaned[cleaned["_source_row"] == "3"]
    assert len(row3) == 1
    assert row3.iloc[0]["postal_code"] == "02134"

    export_df = _read_csv(run_folder / "export_hubspot.csv")
    assert "'=SUM(1,2)" in set(export_df["Notes"])
