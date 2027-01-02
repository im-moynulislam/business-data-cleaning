"""Matching by SKU, writing Shopify price updates and reports. All data is made up."""

import csv
from pathlib import Path


from cleaner.shopify.export_read import read_export
from cleaner.shopify.match import match_prices
from cleaner.shopify.report import write_summary
from cleaner.shopify.supplier_read import read_supplier
from cleaner.shopify.update_file import write_price_update

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples" / "shopify" / "export_before.csv"
HEADER = "Handle,Title,Option1 Name,Option1 Value,Variant SKU,Variant Price"


def write_csv(tmp_path, name, *lines):
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def read_raw_csv(path):
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_bom_csv(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def test_change_one_tshirt_variant_includes_all_four(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price", "DTS-M,15")
    export = read_export(SAMPLE)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = match_prices(export, supplier, "Code")

    by_sku = {row["sku"]: row for row in result.differences}
    assert by_sku["DTS-M"]["status"] == "changed"
    assert by_sku["DTS-M"]["old_price"] == "12.00"
    assert by_sku["DTS-M"]["new_price"] == "15.00"
    assert by_sku["DTS-M"]["change_percent"] == "25.00"
    assert by_sku["DTS-S"]["status"] == "missing"

    out_path = tmp_path / "price_update.csv"
    written = write_price_update(out_path, export, result)
    assert written == out_path and out_path.exists()

    raw = out_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")  # no BOM
    assert b"\r\n" not in raw  # LF only

    rows = read_raw_csv(out_path)
    assert list(rows[0].keys()) == ["Handle", "Title", "Option1 Name", "Option1 Value", "Variant SKU", "Variant Price"]
    assert [r["Variant SKU"] for r in rows] == ["DTS-S", "DTS-M", "DTS-L", "DTS-XL"]
    assert [r["Variant Price"] for r in rows] == ["12.00", "15.00", "12.50", "13.00"]
    assert rows[0]["Title"] == "Demo Cotton T-Shirt"
    assert rows[0]["Option1 Name"] == "Size"
    assert all(r["Title"] == "" and r["Option1 Name"] == "" for r in rows[1:])


def test_same_price_different_format_and_no_changes(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price", "DTS-S,12", "DTS-M,12.00")
    export = read_export(SAMPLE)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = match_prices(export, supplier, "Code")

    by_sku = {row["sku"]: row for row in result.differences}
    assert by_sku["DTS-S"]["status"] == "same"
    assert by_sku["DTS-M"]["status"] == "same"

    out_path = tmp_path / "price_update.csv"
    written = write_price_update(out_path, export, result)
    assert written is None
    assert not out_path.exists()

    summary_path = tmp_path / "summary.txt"
    write_summary(summary_path, result, supplier, updated_file=None)
    assert "no price changes" in summary_path.read_text(encoding="utf-8").lower()


def test_duplicate_store_sku_and_missing_and_new(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,DUP-1,10.00",
        "b,Prod B,Size,S,DUP-1,11.00",
        "c,Prod C,Size,S,ONLY-STORE,5.00",
    )
    sup_path = write_csv(
        tmp_path, "sup.csv", "Code,Price",
        "DUP-1,12.00",
        "ONLY-SUP,7.50",
    )
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = match_prices(export, supplier, "Code")

    dup_rows = [r for r in result.differences if r["sku"] == "DUP-1"]
    assert len(dup_rows) == 2
    assert all(r["status"] == "blocked" and r["reason"] for r in dup_rows)

    by_sku = {r["sku"]: r for r in result.differences if r["sku"] != "DUP-1"}
    assert by_sku["ONLY-STORE"]["status"] == "missing"
    assert by_sku["ONLY-SUP"]["status"] == "new"
    assert by_sku["ONLY-SUP"]["new_price"] == "7.50"
    assert by_sku["ONLY-SUP"]["store_row"] == ""


def test_rejected_supplier_row_blocks_store_sku(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,BAD-SUP,10.00",
        "b,Prod B,Size,S,GOOD-SUP,10.00",
    )
    sup_path = write_csv(
        tmp_path, "sup.csv", "Code,Price",
        "BAD-SUP,not-a-price",
        "GOOD-SUP,11.00",
    )
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = match_prices(export, supplier, "Code")

    by_sku = {r["sku"]: r for r in result.differences}
    assert by_sku["BAD-SUP"]["status"] == "blocked"
    assert "supplier" in by_sku["BAD-SUP"]["reason"].lower()
    assert by_sku["GOOD-SUP"]["status"] == "changed"


def test_unreadable_store_price_holds_whole_product(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,A-S,10.00",
        "a,,,M,A-M,bad",
        "b,Prod B,Size,S,B-S,5.00",
    )
    sup_path = write_csv(
        tmp_path, "sup.csv", "Code,Price",
        "A-S,12.00",
        "A-M,13.00",
        "B-S,6.00",
    )
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = match_prices(export, supplier, "Code")

    by_sku = {r["sku"]: r for r in result.differences}
    assert by_sku["A-S"]["status"] == "blocked"
    assert by_sku["A-M"]["status"] == "blocked"
    assert by_sku["B-S"]["status"] == "changed"

    out_path = tmp_path / "price_update.csv"
    write_price_update(out_path, export, result)
    rows = read_raw_csv(out_path)
    assert [r["Variant SKU"] for r in rows] == ["B-S"]


def test_scientific_sku_holds_whole_product(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,A-S,10.00",
        "a,,,M,2E+12,10.00",
    )
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price", "A-S,12.00")
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = match_prices(export, supplier, "Code")

    assert all(r["status"] == "blocked" for r in result.differences)
    assert write_price_update(tmp_path / "price_update.csv", export, result) is None


def test_leading_zeros_and_case_sensitivity(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,000123,10.00",
        "b,Prod B,Size,S,ab-1,10.00",
    )
    sup_path = write_csv(
        tmp_path, "sup.csv", "Code,Price",
        "123,15.00",
        "AB-1,15.00",
        "000123,11.00",
    )
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = match_prices(export, supplier, "Code")

    by_sku = {r["sku"]: r for r in result.differences}
    assert by_sku["000123"]["status"] == "changed"
    assert by_sku["000123"]["new_price"] == "11.00"
    assert by_sku["123"]["status"] == "new"
    assert by_sku["ab-1"]["status"] == "missing"
    assert by_sku["AB-1"]["status"] == "new"
