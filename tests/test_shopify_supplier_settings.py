"""Messy supplier files, skipped category rows, multi-sheet xlsx and saved settings. All data is made up."""

import csv
import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook

from cleaner.errors import CleanerError
from cleaner.shopify.report import write_skipped, write_summary
from cleaner.shopify.supplier_read import read_supplier
from cleaner.shopify.supplier_settings import (
    check_expected_columns,
    load_supplier_settings,
    save_supplier_settings,
)

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples" / "shopify" / "export_before.csv"


def write_csv(tmp_path, name, *lines):
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def read_bom(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def test_title_lines_and_category_rows_skipped(tmp_path):
    sup_path = write_csv(
        tmp_path, "sup.csv",
        "Demo Supplier Price List",
        "Code,Name,Cost",
        ",Tops,",
        "DTS-M,T-Shirt M,13.00",
        ",Accessories,",
        "DTS-L,T-Shirt L,bad",
        "ONLY-SKU,,",
        ",Only Price? No,9.00",
    )
    data = read_supplier(sup_path, "Code", "Cost", header_row="auto")
    assert [(i.sku, i.price) for i in data.accepted] == [("DTS-M", Decimal("13.00"))]
    assert [r.row for r in data.skipped] == [3, 5]
    assert [r.row for r in data.rejected] == [6, 7, 8]
    # Every data row (rows 3..8 = 6 rows) is accepted, rejected, or skipped.
    assert len(data.accepted) + len(data.rejected) + len(data.skipped) == 6

    skipped_path = tmp_path / "skipped_rows.csv"
    write_skipped(skipped_path, data)
    assert skipped_path.read_bytes().startswith(b"\xef\xbb\xbf")
    rows = read_bom(skipped_path)
    assert [r["Name"] for r in rows] == ["Tops", "Accessories"]


def test_two_sheets_xlsx(tmp_path):
    book = Workbook()
    ws1 = book.active
    ws1.title = "Shirts"
    ws1.append(["Code", "Name", "Cost"])
    ws1.append(["", "Shirts Section", ""])
    ws1.append(["DTS-S", "Tee S", 12.50])
    ws2 = book.create_sheet("Bottles")
    ws2.append(["Code", "Name", "Cost"])
    ws2.append(["DWB-BLU", "Bottle Blue", 9.90])
    path = tmp_path / "multi.xlsx"
    book.save(path)

    data = read_supplier(path, "Code", "Cost", sheet="all", header_row="auto")
    assert [(i.sku, i.price) for i in data.accepted] == [
        ("DTS-S", Decimal("12.5")),
        ("DWB-BLU", Decimal("9.9")),
    ]
    assert len(data.skipped) == 1
    assert data.rejected == []


def test_unknown_key_in_settings_is_error(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"sku_column": "Code", "bogus_key": 123}), encoding="utf-8")
    with pytest.raises(CleanerError) as err:
        load_supplier_settings(path)
    assert "bogus_key" in str(err.value)


def test_renamed_column_stops_run_before_writing(tmp_path):
    with pytest.raises(CleanerError) as err:
        check_expected_columns(["ItemCode", "Cost"], ["Code", "Cost"])
    msg = str(err.value)
    assert "Code" in msg and "ItemCode" in msg

    sup_path = write_csv(tmp_path, "sup.csv", "ItemCode,Cost", "DTS-M,13.00")
    settings_path = tmp_path / "settings.json"
    save_supplier_settings(settings_path, {
        "sku_column": "Code",
        "price_column": "Cost",
        "columns": ["Code", "Cost"],
    })
    out_dir = tmp_path / "out"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    proc = subprocess.run(
        [
            sys.executable, "-m", "cleaner.shopify",
            "--export", str(SAMPLE),
            "--supplier", str(sup_path),
            "--supplier-settings", str(settings_path),
            "--out", str(out_dir),
        ],
        capture_output=True, text=True, env=env,
    )
    assert proc.returncode != 0
    assert "Code" in proc.stderr and "ItemCode" in proc.stderr
    assert not out_dir.exists()


def test_save_then_load_gives_same_result(tmp_path):
    sup_path = write_csv(
        tmp_path, "sup.csv",
        "Supplier Banner",
        "Code,Name,Cost",
        ",Category A,",
        "DTS-M,Tee M,13.00",
    )
    settings_path = tmp_path / "sup_settings.json"
    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}

    p1 = subprocess.run(
        [
            sys.executable, "-m", "cleaner.shopify",
            "--export", str(SAMPLE),
            "--supplier", str(sup_path),
            "--sku-column", "Code",
            "--price-column", "Cost",
            "--header-row", "auto",
            "--save-supplier-settings", str(settings_path),
            "--out", str(out1),
        ],
        capture_output=True, text=True, env=env,
    )
    assert p1.returncode == 0, p1.stderr
    saved = json.loads(settings_path.read_text(encoding="utf-8"))
    assert saved["columns"] == ["Code", "Name", "Cost"]
    assert saved["sku_column"] == "Code"
    assert saved["price_column"] == "Cost"

    p2 = subprocess.run(
        [
            sys.executable, "-m", "cleaner.shopify",
            "--export", str(SAMPLE),
            "--supplier", str(sup_path),
            "--supplier-settings", str(settings_path),
            "--out", str(out2),
        ],
        capture_output=True, text=True, env=env,
    )
    assert p2.returncode == 0, p2.stderr
    f1 = next(p for p in (out1 / "shopify").iterdir() if p.is_dir())
    f2 = next(p for p in (out2 / "shopify").iterdir() if p.is_dir())
    assert (f1 / "price_update.csv").read_text(encoding="utf-8") == (f2 / "price_update.csv").read_text(encoding="utf-8")
    assert (f1 / "skipped_rows.csv").read_text(encoding="utf-8-sig") == (f2 / "skipped_rows.csv").read_text(encoding="utf-8-sig")


def test_read_error_does_not_leak_cell_values(tmp_path):
    # Duplicate header values from a messy row should not leak SECRET-VALUE in error text.
    sup_path = write_csv(tmp_path, "broken.csv", "SECRET-VALUE,SECRET-VALUE", "A,1")
    with pytest.raises(CleanerError) as err:
        read_supplier(sup_path, "Code", "Cost")
    msg = str(err.value)
    assert "SECRET-VALUE" not in msg
    assert "header" in msg.lower() or "sheet" in msg.lower()


def test_summary_includes_skipped_count(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Name,Cost", ",Cat,", "DTS-M,Tee,13.00")
    data = read_supplier(sup_path, "Code", "Cost")
    from cleaner.shopify.match import MatchResult
    empty_match = MatchResult([], {}, set(), {"changed": 0, "held": 0, "same": 0, "new": 0, "missing": 0, "blocked": 0})
    summary_path = tmp_path / "summary.txt"
    write_summary(summary_path, empty_match, data, updated_file=None)
    assert "Skipped supplier rows: 1" in summary_path.read_text(encoding="utf-8")
