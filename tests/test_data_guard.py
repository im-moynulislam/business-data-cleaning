"""Tests for tools/check_no_client_data.py (uses fake paths only)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "check_no_client_data.py"


def _load_guard():
    spec = importlib.util.spec_from_file_location("check_no_client_data", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_allowed_paths_pass():
    guard = _load_guard()
    allowed = [
        "samples/leads.csv",
        "samples/projects/sales/expected/sales_cleaned.csv",
        "tests/fixtures/tiny.xlsx",
        "clients/example_leads.json",
        "src/cleaner/cli.py",
        "README.md",
    ]
    assert guard.find_disallowed(allowed) == []
    assert guard.main(["--paths", *allowed]) == 0


def test_disallowed_data_files_fail_with_paths_only(capsys):
    guard = _load_guard()
    bad = [
        "real_leads.csv",
        "deliver/export_hubspot.csv",
        "clients/acme.json",
        "folder/বিক্রয়.xlsx",
        "archive.zip",
        "report.pdf",
        "data.sqlite3",
        "sheet.ods",
        "book.xlsb",
    ]
    assert guard.main(["--paths", *bad]) == 1
    err = capsys.readouterr().err
    for item in bad:
        assert item in err
    assert "Refused:" in err


def test_windows_backslashes_and_nested_clients_example():
    guard = _load_guard()
    assert guard.is_allowed(r"samples\practice\a_us_tradeshow.csv")
    assert not guard.is_allowed(r"jobs\client1\input\leads.csv")
    assert not guard.is_allowed("clients/sub/example_fake.json")
    assert not guard.is_allowed("clients/example_not_json.csv")
