"""Safety output files and the command line. All data is made up."""

import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

from cleaner.shopify.export_read import read_export
from cleaner.shopify.match import match_prices
from cleaner.shopify.report import write_differences, write_held_changes, write_summary
from cleaner.shopify.safety import apply_safety
from cleaner.shopify.supplier_read import read_supplier
from cleaner.shopify.update_file import write_price_update
from test_shopify_safety import write_csv, read_utf8, read_bom

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples" / "shopify" / "export_before.csv"
HEADER = "Handle,Title,Option1 Name,Option1 Value,Variant SKU,Variant Price,Variant Compare At Price,Cost per item"

def test_compare_at_note_and_not_in_update_file(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,CMP-EQ,10.00,11.00,",
        "b,Prod B,Size,S,CMP-LT,10.00,12.00,",
    )
    sup_path = write_csv(
        tmp_path, "sup.csv", "Code,Price",
        "CMP-EQ,11.00",
        "CMP-LT,11.00",
    )
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = apply_safety(match_prices(export, supplier, "Code"), export, max_change=Decimal("20"))

    by_sku = {r["sku"]: r for r in result.differences}
    assert by_sku["CMP-EQ"]["status"] == "changed"
    assert "compare-at" in by_sku["CMP-EQ"]["reason"].lower()
    assert by_sku["CMP-LT"]["status"] == "changed"
    assert "compare-at" not in by_sku["CMP-LT"]["reason"].lower()

    out_path = tmp_path / "price_update.csv"
    write_price_update(out_path, export, result)
    rows = read_utf8(out_path)
    assert "Variant Compare At Price" not in rows[0]


def test_held_changes_report_and_summary_warning(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price", "DTS-M,18.00")
    export = read_export(SAMPLE)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = apply_safety(match_prices(export, supplier, "Code"), export, max_change=Decimal("20"))

    held_path = tmp_path / "held_changes.csv"
    diff_path = tmp_path / "differences.csv"
    summary_path = tmp_path / "summary.txt"
    write_held_changes(held_path, result)
    write_differences(diff_path, result)
    write_summary(summary_path, result, supplier, updated_file=None)

    assert held_path.read_bytes().startswith(b"\xef\xbb\xbf")
    rows = read_bom(held_path)
    assert list(rows[0].keys()) == [
        "approve", "sku", "handle", "option", "old_price", "new_price", "change_percent", "reason", "cost",
    ]
    assert rows[0]["approve"] == ""
    assert rows[0]["sku"] == "DTS-M"

    summary = summary_path.read_text(encoding="utf-8")
    assert "Held: 1" in summary
    assert "Approved: 0" in summary
    assert "import soon after making a fresh, unfiltered export" in summary.lower()


def test_cli_with_max_change_and_approvals(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price", "DTS-M,15.00")
    app_path = write_csv(
        tmp_path, "approvals.csv",
        "approve,sku,handle,option,old_price,new_price,change_percent,reason,cost",
        "yes,DTS-M,demo-cotton-tshirt,M,12.00,15.00,25.00,,",
    )
    out_dir = tmp_path / "out"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    proc = subprocess.run(
        [
            sys.executable, "-m", "cleaner.shopify",
            "--export", str(SAMPLE),
            "--supplier", str(sup_path),
            "--sku-column", "Code",
            "--price-column", "Price",
            "--max-change", "20",
            "--approvals", str(app_path),
            "--out", str(out_dir),
        ],
        capture_output=True, text=True, env=env,
    )
    assert proc.returncode == 0, proc.stderr
    assert "DTS-M" not in proc.stdout
    folder = next(p for p in (out_dir / "shopify").iterdir() if p.is_dir())
    assert (folder / "price_update.csv").exists()
    assert (folder / "held_changes.csv").exists()
    assert "Approved: 1" in (folder / "summary.txt").read_text(encoding="utf-8")
