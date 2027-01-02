"""Stock matching, flags, independent price/stock rejection and stock_update.csv. All data is made up."""

import csv
from pathlib import Path

import pytest

from cleaner.shopify.export_read import read_export
from cleaner.shopify.match import match_prices
from cleaner.shopify.safety import apply_safety
from cleaner.shopify.stock import (
    match_stock,
    parse_stock,
    read_supplier_stock,
)
from cleaner.shopify.supplier_read import read_supplier
from cleaner.shopify.update_file import write_stock_update

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples" / "shopify" / "export_before.csv"
HEADER = (
    "Handle,Title,Option1 Name,Option1 Value,Variant SKU,"
    "Variant Inventory Tracker,Variant Inventory Qty,Variant Price"
)


def write_csv(tmp_path, name, *lines):
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def read_utf8(path):
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_bom(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.mark.parametrize("text, expected", [
    ("0", 0), ("25", 25), ("1,200", 1200), ("out of stock", 0), ("  Out Of Stock  ", 0),
])
def test_accepted_stock_forms(text, expected):
    value, reason = parse_stock(text)
    assert value == expected and reason is None


@pytest.mark.parametrize("text", ["", "10+", "in stock", "12.5", "-5", "many"])
def test_rejected_stock_forms_default(text):
    value, reason = parse_stock(text)
    assert value is None and reason is not None


def test_plus_and_in_stock_flags():
    assert parse_stock("10+")[0] is None
    assert parse_stock("10+", plus_means_minimum=True) == (10, None)
    assert parse_stock("in stock")[0] is None
    assert parse_stock("in stock", in_stock_quantity=7) == (7, None)
    assert parse_stock("  In Stock ", in_stock_quantity=0) == (0, None)


def test_conflicting_stock_rejects_sku(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price,Qty", "A,10,5", "A,10,6", "B,10,3", "B,10,3")
    data = read_supplier_stock(sup_path, "Code", "Qty")
    assert [(i.sku, i.qty) for i in data.accepted] == [("B", 3)]
    assert [r.row for r in data.rejected] == [2, 3, 5]


def test_price_good_stock_bad_and_reverse(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,P-OK-S-BAD,shopify,5,10.00",
        "b,Prod B,Size,S,P-BAD-S-OK,shopify,5,10.00",
    )
    sup_path = write_csv(
        tmp_path, "sup.csv", "Code,Price,Qty",
        "P-OK-S-BAD,11.00,10+",
        "P-BAD-S-OK,bad,8",
    )
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    stock_data = read_supplier_stock(sup_path, "Code", "Qty")

    assert [i.sku for i in supplier.accepted] == ["P-OK-S-BAD"]
    assert [i.sku for i in stock_data.accepted] == ["P-BAD-S-OK"]

    price_match = apply_safety(match_prices(export, supplier, "Code"), export)
    stock_match = match_stock(export, stock_data, "Code")
    by_sku_p = {r["sku"]: r for r in price_match.differences}
    assert by_sku_p["P-OK-S-BAD"]["status"] == "changed"
    assert by_sku_p["P-BAD-S-OK"]["status"] == "blocked"
    assert stock_match.rows_by_sku["P-OK-S-BAD"]["stock_status"] == "blocked"
    assert stock_match.rows_by_sku["P-BAD-S-OK"]["stock_status"] == "changed"
    assert stock_match.rows_by_sku["P-BAD-S-OK"]["new_stock"] == "8"


def test_untracked_variant_holds_whole_product(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,A-S,shopify,5,10.00",
        "a,,,M,A-M,,5,10.00",
        "b,Prod B,Size,S,B-S,shopify,5,10.00",
    )
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price,Qty", "A-S,10,9", "B-S,10,9")
    export = read_export(exp_path)
    stock_data = read_supplier_stock(sup_path, "Code", "Qty")
    stock_match = match_stock(export, stock_data, "Code")

    assert stock_match.rows_by_sku["A-S"]["stock_status"] == "blocked"
    assert stock_match.rows_by_sku["A-M"]["stock_status"] == "blocked"
    assert stock_match.rows_by_sku["B-S"]["stock_status"] == "changed"

    out_path = tmp_path / "stock_update.csv"
    write_stock_update(out_path, export, stock_match)
    rows = read_utf8(out_path)
    assert [r["Variant SKU"] for r in rows] == ["B-S"]
    assert [r["Variant Inventory Qty"] for r in rows] == ["9"]


def test_stock_update_keeps_all_variants(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price,Qty", "DTS-M,12.00,100")
    export = read_export(SAMPLE)
    stock_data = read_supplier_stock(sup_path, "Code", "Qty")
    stock_match = match_stock(export, stock_data, "Code")

    out_path = tmp_path / "stock_update.csv"
    written = write_stock_update(out_path, export, stock_match)
    assert written == out_path
    assert not out_path.read_bytes().startswith(b"\xef\xbb\xbf")

    rows = read_utf8(out_path)
    assert list(rows[0].keys()) == [
        "Handle", "Title", "Option1 Name", "Option1 Value", "Variant SKU", "Variant Inventory Qty",
    ]
    assert [r["Variant SKU"] for r in rows] == ["DTS-S", "DTS-M", "DTS-L", "DTS-XL"]
    assert [r["Variant Inventory Qty"] for r in rows] == ["40", "100", "30", "10"]
