"""Stock reports and the command line. All data is made up."""

import os
import subprocess
import sys
from pathlib import Path


from cleaner.shopify.export_read import read_export
from cleaner.shopify.match import match_prices
from cleaner.shopify.report import write_differences, write_rejected, write_summary
from cleaner.shopify.safety import apply_safety
from cleaner.shopify.stock import (
    match_stock,
    merge_stock_into_match,
    read_supplier_stock,
)
from cleaner.shopify.supplier_read import read_supplier
from test_shopify_stock import write_csv, read_utf8, read_bom

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples" / "shopify" / "export_before.csv"
HEADER = (
    "Handle,Title,Option1 Name,Option1 Value,Variant SKU,"
    "Variant Inventory Tracker,Variant Inventory Qty,Variant Price"
)

def test_no_stock_column_keeps_same_output(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price", "DTS-M,13.00")
    export = read_export(SAMPLE)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = apply_safety(match_prices(export, supplier, "Code"), export)

    diff_path = tmp_path / "differences.csv"
    write_differences(diff_path, result)
    rows = read_bom(diff_path)
    assert "old_stock" not in rows[0]
    assert "new_stock" not in rows[0]
    assert "stock_status" not in rows[0]


def test_differences_and_summary_include_stock_and_warning(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price,Qty", "DTS-M,13.00,99")
    export = read_export(SAMPLE)
    supplier = read_supplier(sup_path, "Code", "Price")
    stock_data = read_supplier_stock(sup_path, "Code", "Qty")
    price_result = apply_safety(match_prices(export, supplier, "Code"), export)
    stock_match = match_stock(export, stock_data, "Code")
    merged = merge_stock_into_match(price_result, stock_match)

    diff_path = tmp_path / "differences.csv"
    rej_path = tmp_path / "rejected.csv"
    summary_path = tmp_path / "summary.txt"
    write_differences(diff_path, merged, include_stock=True)
    write_rejected(rej_path, supplier, stock_data=stock_data)
    write_summary(summary_path, merged, supplier, updated_file=None, stock_match=stock_match, stock_file=tmp_path / "stock_update.csv")

    rows = read_bom(diff_path)
    m_row = next(r for r in rows if r["sku"] == "DTS-M")
    assert m_row["old_stock"] == "55"
    assert m_row["new_stock"] == "99"
    assert m_row["stock_status"] == "changed"

    summary = summary_path.read_text(encoding="utf-8").lower()
    assert "sales made after the export will be overwritten" in summary
    assert "one location only" in summary


def test_cli_with_stock_column(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price,Qty", "DTS-M,13.00,10+")
    out_dir = tmp_path / "out"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    proc = subprocess.run(
        [
            sys.executable, "-m", "cleaner.shopify",
            "--export", str(SAMPLE),
            "--supplier", str(sup_path),
            "--sku-column", "Code",
            "--price-column", "Price",
            "--stock-column", "Qty",
            "--plus-means-minimum",
            "--out", str(out_dir),
        ],
        capture_output=True, text=True, env=env,
    )
    assert proc.returncode == 0, proc.stderr
    assert "DTS-M" not in proc.stdout
    folder = next(p for p in (out_dir / "shopify").iterdir() if p.is_dir())
    assert (folder / "price_update.csv").exists()
    assert (folder / "stock_update.csv").exists()
    rows = read_utf8(folder / "stock_update.csv")
    assert [r["Variant SKU"] for r in rows] == ["DTS-S", "DTS-M", "DTS-L", "DTS-XL"]
    assert [r["Variant Inventory Qty"] for r in rows] == ["40", "10", "30", "10"]
