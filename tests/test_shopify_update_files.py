"""Update files, report escaping and the command line. All data is made up."""

import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from cleaner.errors import CleanerError
from cleaner.shopify.export_read import read_export
from cleaner.shopify.match import match_prices
from cleaner.shopify.report import escape_formula, write_differences, write_rejected
from cleaner.shopify.supplier_read import read_supplier
from cleaner.shopify.update_file import verify_update_file, write_price_update
from test_shopify_update import write_csv, read_raw_csv, read_bom_csv

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples" / "shopify" / "export_before.csv"
HEADER = "Handle,Title,Option1 Name,Option1 Value,Variant SKU,Variant Price"

def test_option2_product_and_image_row_excluded(tmp_path):
    header = "Handle,Title,Option1 Name,Option1 Value,Option2 Name,Option2 Value,Variant SKU,Variant Price"
    exp_path = write_csv(
        tmp_path, "exp.csv", header,
        "shirt,Shirt,Color,Red,Size,S,SH-RS,10.00",
        "shirt,,,Red,,M,SH-RM,10.00",
        "shirt,,,,,,,",  # image-only row
    )
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price", "SH-RM,12.5")
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = match_prices(export, supplier, "Code")

    out_path = tmp_path / "price_update.csv"
    write_price_update(out_path, export, result)
    rows = read_raw_csv(out_path)
    assert list(rows[0].keys()) == [
        "Handle", "Title", "Option1 Name", "Option1 Value",
        "Option2 Name", "Option2 Value", "Variant SKU", "Variant Price",
    ]
    assert [r["Variant SKU"] for r in rows] == ["SH-RS", "SH-RM"]
    assert [r["Variant Price"] for r in rows] == ["10.00", "12.50"]


def test_formula_escaping_in_reports_only():
    assert escape_formula("=SUM(A1)") == "'=SUM(A1)"
    assert escape_formula("+cmd") == "'+cmd"
    assert escape_formula("-cmd") == "'-cmd"
    assert escape_formula("@foo") == "'@foo"
    assert escape_formula("-5.00") == "-5.00"
    assert escape_formula("+12.5") == "+12.5"
    assert escape_formula("12.00") == "12.00"


def test_reports_have_bom_and_escape_formulas(tmp_path):
    exp_path = write_csv(tmp_path, "exp.csv", HEADER, "a,Prod A,Size,S,=BAD,10.00")
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price", "=BAD,bad", "+HACK,12.00")
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = match_prices(export, supplier, "Code")

    diff_path = tmp_path / "differences.csv"
    rej_path = tmp_path / "rejected.csv"
    write_differences(diff_path, result)
    write_rejected(rej_path, supplier)

    assert diff_path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert rej_path.read_bytes().startswith(b"\xef\xbb\xbf")
    diff_rows = read_bom_csv(diff_path)
    assert diff_rows[0]["sku"] == "'=BAD"
    assert diff_rows[1]["sku"] == "'+HACK"
    rej_rows = read_bom_csv(rej_path)
    assert rej_rows[0]["Code"] == "'=BAD"


def test_verify_update_file_deletes_on_mismatch(tmp_path):
    export = read_export(SAMPLE)
    out_path = tmp_path / "price_update.csv"
    out_path.write_text("Handle,Title,Option1 Name,Option1 Value,Variant SKU,Variant Price\n", encoding="utf-8")
    columns = ["Handle", "Title", "Option1 Name", "Option1 Value", "Variant SKU", "Variant Price"]
    expected_rows = [v for v in export.variants if v.handle == "demo-cotton-tshirt"]
    with pytest.raises(CleanerError):
        verify_update_file(out_path, export, columns, expected_rows, {"DTS-M": Decimal("15.00")})
    assert not out_path.exists()


def test_cli_end_to_end(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price", "DTS-M,14.50", "DTS-L,12.50", "NEW-99,8.00", "BAD-1,abc")
    out_dir = tmp_path / "out"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    proc = subprocess.run(
        [
            sys.executable, "-m", "cleaner.shopify",
            "--export", str(SAMPLE),
            "--supplier", str(sup_path),
            "--sku-column", "Code",
            "--price-column", "Price",
            "--max-change", "25",  # 12.00 -> 14.50 is above the default limit of 20
            "--out", str(out_dir),
        ],
        capture_output=True, text=True, env=env,
    )
    assert proc.returncode == 0, proc.stderr
    assert "DTS-M" not in proc.stdout and "NEW-99" not in proc.stdout and "BAD-1" not in proc.stdout
    run_folders = [p for p in (out_dir / "shopify").iterdir() if p.is_dir()]
    assert len(run_folders) == 1
    folder = run_folders[0]
    for name in ("price_update.csv", "differences.csv", "rejected.csv", "summary.txt"):
        assert (folder / name).exists(), f"missing {name}"
    rows = read_raw_csv(folder / "price_update.csv")
    assert [r["Variant SKU"] for r in rows] == ["DTS-S", "DTS-M", "DTS-L", "DTS-XL"]
    assert [r["Variant Price"] for r in rows] == ["12.00", "14.50", "12.50", "13.00"]
