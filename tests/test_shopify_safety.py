"""Safety limits, cost checks, approvals and compare-at notes. All data is made up."""

import csv
from decimal import Decimal
from pathlib import Path

from cleaner.shopify.export_read import read_export
from cleaner.shopify.match import match_prices
from cleaner.shopify.safety import apply_safety, read_approvals
from cleaner.shopify.supplier_read import read_supplier
from cleaner.shopify.update_file import write_price_update

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples" / "shopify" / "export_before.csv"
HEADER = "Handle,Title,Option1 Name,Option1 Value,Variant SKU,Variant Price,Variant Compare At Price,Cost per item"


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


def test_exactly_at_limit_applied_and_just_above_held(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,AT-20,10.00,,",
        "b,Prod B,Size,S,OVER-20,10.00,,",
    )
    sup_path = write_csv(
        tmp_path, "sup.csv", "Code,Price",
        "AT-20,12.00",
        "OVER-20,12.01",
    )
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    raw_match = match_prices(export, supplier, "Code")
    result = apply_safety(raw_match, export, max_change=Decimal("20"))

    by_sku = {r["sku"]: r for r in result.differences}
    assert by_sku["AT-20"]["status"] == "changed"
    assert by_sku["OVER-20"]["status"] == "held"
    assert result.counts["changed"] == 1
    assert result.counts["held"] == 1
    assert [r["sku"] for r in result.held] == ["OVER-20"]
    assert result.held[0]["approve"] == ""


def test_price_cut_over_limit_and_old_price_zero_held(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,CUT-OK,10.00,,",
        "b,Prod B,Size,S,CUT-BIG,10.00,,",
        "c,Prod C,Size,S,ZERO-OLD,0.00,,",
    )
    sup_path = write_csv(
        tmp_path, "sup.csv", "Code,Price",
        "CUT-OK,8.00",
        "CUT-BIG,7.99",
        "ZERO-OLD,5.00",
    )
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = apply_safety(match_prices(export, supplier, "Code"), export, max_change=Decimal("20"))

    by_sku = {r["sku"]: r for r in result.differences}
    assert by_sku["CUT-OK"]["status"] == "changed"
    assert by_sku["CUT-BIG"]["status"] == "held"
    assert by_sku["ZERO-OLD"]["status"] == "held"
    assert "zero" in by_sku["ZERO-OLD"]["reason"].lower()


def test_below_cost_is_held(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,BELOW-COST,10.00,,9.00",
        "b,Prod B,Size,S,AT-COST,10.00,,9.00",
    )
    sup_path = write_csv(
        tmp_path, "sup.csv", "Code,Price",
        "BELOW-COST,8.99",
        "AT-COST,9.00",
    )
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = apply_safety(match_prices(export, supplier, "Code"), export, max_change=Decimal("20"))

    by_sku = {r["sku"]: r for r in result.differences}
    assert by_sku["BELOW-COST"]["status"] == "held"
    assert "cost" in by_sku["BELOW-COST"]["reason"].lower()
    assert result.held[0]["cost"] == "9.00"
    assert by_sku["AT-COST"]["status"] == "changed"


def test_approval_applied_and_stale_approval_counted(tmp_path):
    exp_path = write_csv(
        tmp_path, "exp.csv", HEADER,
        "a,Prod A,Size,S,OK-APP,10.00,,",
        "b,Prod B,Size,S,STALE-APP,10.00,,",
        "c,Prod C,Size,S,NO-APP,10.00,,",
    )
    sup_path = write_csv(
        tmp_path, "sup.csv", "Code,Price",
        "OK-APP,15.00",
        "STALE-APP,16.00",
        "NO-APP,15.00",
    )
    app_path = write_csv(
        tmp_path, "approvals.csv",
        "approve,sku,handle,option,old_price,new_price,change_percent,reason,cost",
        "yes,OK-APP,a,S,10.00,15.00,50.00,,",
        "yes,STALE-APP,b,S,10.00,14.00,40.00,,",
        "no,NO-APP,c,S,10.00,15.00,50.00,,",
    )
    export = read_export(exp_path)
    supplier = read_supplier(sup_path, "Code", "Price")
    approvals = read_approvals(app_path)
    result = apply_safety(match_prices(export, supplier, "Code"), export, max_change=Decimal("20"), approvals=approvals)

    by_sku = {r["sku"]: r for r in result.differences}
    assert by_sku["OK-APP"]["status"] == "changed"
    assert by_sku["STALE-APP"]["status"] == "held"
    assert by_sku["NO-APP"]["status"] == "held"
    assert result.approved_count == 1
    assert result.stale_approvals == 1
    assert [r["sku"] for r in result.held] == ["STALE-APP", "NO-APP"]


def test_held_variant_keeps_old_price_inside_included_product(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price", "DTS-S,13.00", "DTS-M,18.00")
    export = read_export(SAMPLE)
    supplier = read_supplier(sup_path, "Code", "Price")
    result = apply_safety(match_prices(export, supplier, "Code"), export, max_change=Decimal("20"))

    out_path = tmp_path / "price_update.csv"
    write_price_update(out_path, export, result)
    rows = read_utf8(out_path)
    assert [r["Variant SKU"] for r in rows] == ["DTS-S", "DTS-M", "DTS-L", "DTS-XL"]
    assert [r["Variant Price"] for r in rows] == ["13.00", "12.00", "12.50", "13.00"]
