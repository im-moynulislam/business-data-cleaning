"""Reading a Shopify product export and a supplier price file. All data is made up."""

from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook

from cleaner.errors import CleanerError
from cleaner.shopify.export_read import read_export
from cleaner.shopify.supplier_read import read_supplier

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "shopify" / "export_before.csv"
HEADER = "Handle,Title,Option1 Name,Option1 Value,Variant SKU,Variant Price,Variant Barcodes"


def write(tmp_path, name, *lines):
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def export(tmp_path, *rows):
    return read_export(write(tmp_path, "export.csv", HEADER, *rows))


def supplier(tmp_path, *rows):
    return read_supplier(write(tmp_path, "supplier.csv", "Code,Cost", *rows), "Code", "Cost")


def test_sample_export():
    table, variants, problems = read_export(SAMPLE)
    assert len(variants) == 30
    assert len({v.handle for v in variants}) == 25
    assert problems == []
    assert list(table.columns)[:3] == ["Handle", "Title", "Body (HTML)"]
    assert list(table.index) == [v.row for v in variants] == list(range(2, 32))
    shirts = [v for v in variants if v.handle == "demo-cotton-tshirt"]
    assert [v.option_value for v in shirts] == ["S", "M", "L", "XL"]
    assert {(v.title, v.option_name) for v in shirts} == {("Demo Cotton T-Shirt", "Size")}
    assert shirts[2].price == Decimal("12.50") and isinstance(shirts[2].price, Decimal)
    assert table.loc[shirts[1].row, "Title"] == ""  # the table itself is unchanged


def test_missing_columns_are_named(tmp_path):
    path = write(tmp_path, "export.csv", "Handle,Title,Option1 Name,Option1 Value", "h,T,Size,S")
    with pytest.raises(CleanerError) as error:
        read_export(path)
    assert "Variant SKU" in str(error.value) and "Variant Price" in str(error.value)


def test_blank_and_duplicate_sku_and_bad_price(tmp_path):
    data = export(tmp_path, "a,A,Size,S,,5.00,", "a,,,M,X-1,five,", "b,B,Size,S, X-1 ,6.00,")
    assert [v.sku for v in data.variants] == ["", "X-1", "X-1"]
    assert [v.price for v in data.variants] == [Decimal("5.00"), None, Decimal("6.00")]
    assert [p.row for p in data.problems] == [2, 3, 3, 4]
    reasons = " ".join(p.reason for p in data.problems)
    assert "blank" in reasons and "more than one variant" in reasons and "price" in reasons.lower()
    assert "X-1" not in reasons and "five" not in reasons


def test_image_row_is_not_a_variant(tmp_path):
    data = export(tmp_path, "a,A,Size,S,A-S,5.00,", "a,,,,,,")
    assert [v.sku for v in data.variants] == ["A-S"]
    assert data.problems == []
    assert list(data.table.index) == [2, 3]


def test_row_without_handle_is_reported(tmp_path):
    data = export(tmp_path, ",A,Size,S,A-S,5.00,")
    assert data.variants == []
    assert [p.row for p in data.problems] == [2]


def test_scientific_notation_in_sku_and_barcode(tmp_path):
    data = export(tmp_path, "a,A,Size,S,2E+12,5.00,", "b,B,Size,S,B-1,5.00,2.00001E+12")
    assert [p.row for p in data.problems] == [2, 3]
    assert all("scientific" in p.reason and "E+" not in p.reason for p in data.problems)


@pytest.mark.parametrize("text, price", [("12", "12"), ("12.5", "12.5"), ('"1,250.00"', "1250.00"),
                                         ('"1,234,567"', "1234567"), ("0.05", "0.05")])
def test_accepted_prices(tmp_path, text, price):
    data = supplier(tmp_path, f"A,{text}")
    assert [(i.row, i.sku, i.price) for i in data.accepted] == [(2, "A", Decimal(price))]
    assert data.rejected == []


@pytest.mark.parametrize("text", ["", "$12", "৳12", "12 BDT", '"12,50"', "twelve", "12.", ".5", "12.345",
                                  '"12,50.00"', '"0,250"', "1e3", "NaN", "1 2", "১২", "0", "0.00", "-5"])
def test_rejected_prices(tmp_path, text):
    data = supplier(tmp_path, f"A,{text}")
    assert data.accepted == []
    assert [r.row for r in data.rejected] == [2]
    assert "price" in data.rejected[0].reason.lower()


@pytest.mark.parametrize("text", [" 12", "12 ", '"  12  "'])
def test_spaces_around_a_price_are_trimmed(tmp_path, text):
    data = supplier(tmp_path, f"A,{text}")
    assert [i.price for i in data.accepted] == [Decimal("12")] and data.rejected == []


@pytest.mark.parametrize("bad", ["", "$12", "0", "-5"])
def test_a_bad_price_rejects_every_row_of_the_sku(tmp_path, bad):
    data = supplier(tmp_path, "A,1", f" A ,{bad}", "A,1", "A,2", "B,3", "a,4")
    assert [(i.row, i.sku) for i in data.accepted] == [(6, "B"), (7, "a")]
    assert [r.row for r in data.rejected] == [2, 3, 4, 5]
    others = {r.reason for r in data.rejected if r.row != 3}
    assert others == {"Another row of this SKU has a bad price."}
    assert data.rejected[1].reason not in others and "price" in data.rejected[1].reason


def test_supplier_skus(tmp_path):
    data = supplier(tmp_path, "000123,1", "  ab-1 ,2", "AB-1,3", " ,4", "2E+12,5")
    assert [i.sku for i in data.accepted] == ["000123", "ab-1", "AB-1"]
    assert [r.row for r in data.rejected] == [5, 6]
    assert "blank" in data.rejected[0].reason and "scientific" in data.rejected[1].reason
    assert data.rejected[1].cells == {"Code": "2E+12", "Cost": "5"}


def test_duplicates_and_every_row_is_counted(tmp_path):
    data = supplier(tmp_path, "A,1", "B,2", "A,3", "B,2.00", "C,4", ",", "B ,2")
    assert [(i.row, i.sku) for i in data.accepted] == [(3, "B"), (6, "C")]
    reasons = {r.row: r.reason for r in data.rejected}
    assert "different prices" in reasons[2] and "different prices" in reasons[4]
    assert "repeated" in reasons[5].lower() and "repeated" in reasons[8].lower()
    assert sorted([i.row for i in data.accepted] + list(reasons)) == list(range(2, 9))
    assert len(data.accepted) + len(data.rejected) == 7


def test_title_line_above_header(tmp_path):
    path = write(tmp_path, "s.csv", "Demo Supplier price list", "Code,Name,Cost", "007,Mug,3.50")
    data = read_supplier(path, "Code", "Cost")
    assert [(i.row, i.sku, i.price) for i in data.accepted] == [(3, "007", Decimal("3.50"))]
    assert data.rejected == [] and data.notes


def test_xlsx_keeps_leading_zeros(tmp_path):
    book = Workbook()
    sheet = book.active
    for row in (["Demo price list"], ["Code", "Cost"], ["000123", 12.5], [45, 1250], ["X", "12,50"]):
        sheet.append(row)
    sheet["A4"].number_format = "000000"
    book.save(tmp_path / "s.xlsx")
    data = read_supplier(tmp_path / "s.xlsx", "Code", "Cost")
    assert [(i.sku, i.price) for i in data.accepted] == [("000123", Decimal("12.5")), ("000045", Decimal("1250"))]
    assert [r.row for r in data.rejected] == [5]


@pytest.mark.parametrize("sku_column, price_column, missing", [("Item", "Cost", "Item"), ("Code", "Rate", "Rate")])
def test_supplier_missing_column(tmp_path, sku_column, price_column, missing):
    path = write(tmp_path, "s.csv", "Code,Cost", "SECRET-9,1")
    with pytest.raises(CleanerError) as error:
        read_supplier(path, sku_column, price_column)
    assert missing in str(error.value) and "SECRET-9" not in str(error.value)


def test_spaces_around_an_export_price_are_trimmed(tmp_path):
    data = export(tmp_path, "a,A,Size,S,A-S, 5.00 ,")
    assert data.variants[0].price == Decimal("5.00") and data.problems == []
