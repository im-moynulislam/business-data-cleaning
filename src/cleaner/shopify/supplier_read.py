"""Read a supplier price (and optionally stock) file into accepted, rejected and skipped rows.

Every data row ends up in exactly one of the three. A price or stock value
is never guessed, and errors/reasons never contain cell values."""

import re
from decimal import Decimal
from typing import NamedTuple

from cleaner.errors import CleanerError
from cleaner.io.readers import read_table
from cleaner.shopify.export_read import clean_sku, is_scientific, parse_price, require_columns
from cleaner.shopify.supplier_settings import check_expected_columns

WHOLE_NUMBER = re.compile(r"(?:[0-9]+|[1-9][0-9]{0,2}(?:,[0-9]{3})+)")
PLUS_NUMBER = re.compile(r"((?:[0-9]+|[1-9][0-9]{0,2}(?:,[0-9]{3})+))\+")
DECIMAL_NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)")
META_COLUMNS = ("_sheet", "_sheet_row")


class Item(NamedTuple):
    row: int
    sku: str
    price: Decimal


class StockItem(NamedTuple):
    row: int
    sku: str
    qty: int


class Rejected(NamedTuple):
    row: int
    cells: dict  # all original cells, column name -> text
    reason: str


class SupplierData(NamedTuple):
    accepted: list
    rejected: list
    notes: list  # what the reader wants the person to know (skipped lines, sheets)
    skipped: list = []  # category/note rows (exactly one cell filled, not SKU or price)
    columns: list = []  # column names found in the supplier file (excluding _sheet/_sheet_row)


def _safe_read_supplier_table(path, sheet=None, header_row="auto"):
    """Read the supplier table without leaking cell values in reader errors."""
    options = {"header_row": header_row if header_row is not None else "auto"}
    try:
        return read_table(path, sheet=sheet, options=options)
    except CleanerError as error:
        if str(error).startswith("Could not find "):
            raise CleanerError("Could not find the supplier file.") from error
        raise CleanerError(
            "Could not read the supplier file. Check the file format, "
            "header row (--header-row), and sheet (--sheet)."
        ) from error


def _is_category_or_note(cells, sku_column, price_column):
    """True when exactly one non-meta cell is filled and neither SKU nor price is filled."""
    filled = [k for k, v in cells.items() if k not in META_COLUMNS and v.strip()]
    if len(filled) != 1:
        return False
    return not clean_sku(cells.get(sku_column, "")) and not cells.get(price_column, "").strip()


def _why_rejected(sku, price_text):
    """The reason this row cannot be used, or None."""
    if not sku.strip():
        return "The SKU is blank."
    if is_scientific(sku):
        return "The SKU is in scientific notation (Excel damage)."
    if not price_text.strip():
        return "The price is blank."
    if price_text.startswith("-") and parse_price(price_text[1:]) is not None:
        return "The price is negative."
    price = parse_price(price_text)
    if price is None:
        return "The price is not in an accepted form (examples: 12, 12.5, 1,250.00)."
    return "The price is zero." if price == 0 else None


def parse_stock(text, plus_means_minimum=False, in_stock_quantity=None):
    """Return (int_qty, None) if accepted, or (None, reason) if rejected."""
    cleaned = text.strip(" ")
    if not cleaned:
        return None, "The stock value is blank."
    lowered = cleaned.lower()
    if lowered == "out of stock":
        return 0, None
    if lowered == "in stock":
        if in_stock_quantity is not None:
            return in_stock_quantity, None
        return None, "Text stock value 'in stock' is not accepted without --in-stock-quantity."
    plus_match = PLUS_NUMBER.fullmatch(cleaned)
    if plus_match:
        if plus_means_minimum:
            return int(plus_match.group(1).replace(",", "")), None
        return None, "Plus-quantity stock values are not accepted without --plus-means-minimum."
    if cleaned.startswith("-") and WHOLE_NUMBER.fullmatch(cleaned[1:]):
        return None, "The stock value is negative."
    if DECIMAL_NUMBER.fullmatch(cleaned):
        return None, "The stock value must be a whole number."
    if WHOLE_NUMBER.fullmatch(cleaned):
        return int(cleaned.replace(",", "")), None
    return None, "The stock value is not in an accepted form."


def _finalize_supplier(usable, rejected, skipped, values_by_sku, bad_skus, notes, columns, kind):
    accepted, seen = [], set()
    for item, cells in usable:
        if item.sku in bad_skus:
            rejected.append(Rejected(item.row, cells, f"Another row of this SKU has a bad {kind}."))
        elif len(values_by_sku[item.sku]) > 1:
            rejected.append(Rejected(item.row, cells, f"The same SKU has different {kind}s."))
        elif item.sku in seen:
            rejected.append(Rejected(item.row, cells, f"Repeated row: the same SKU and {kind} appear above."))
        else:
            accepted.append(item)
            seen.add(item.sku)
    return SupplierData(
        accepted, sorted(rejected, key=lambda r: r.row), notes,
        sorted(skipped, key=lambda r: r.row), columns,
    )


def read_supplier(path, sku_column, price_column, sheet=None, header_row="auto", expected_columns=None):
    """Read the supplier price file into accepted, rejected and skipped rows."""
    table = _safe_read_supplier_table(path, sheet=sheet, header_row=header_row)
    columns = [c for c in table.columns if c not in META_COLUMNS]
    check_expected_columns(columns, expected_columns)
    require_columns(table, (sku_column, price_column), "supplier file")
    rejected, skipped, usable = [], [], []
    prices, bad_price = {}, set()
    for row, cells in zip(table.index, table.to_dict("records")):
        if _is_category_or_note(cells, sku_column, price_column):
            skipped.append(Rejected(row, cells, "Category or note row."))
            continue
        sku, price_text = clean_sku(cells[sku_column]), cells[price_column].strip(" ")
        reason = _why_rejected(sku, price_text)
        if reason:
            rejected.append(Rejected(row, cells, reason))
            if sku.strip() and not is_scientific(sku):
                bad_price.add(sku)
            continue
        item = Item(row, sku, parse_price(price_text))
        usable.append((item, cells))
        prices.setdefault(sku, set()).add(item.price)
    return _finalize_supplier(usable, rejected, skipped, prices, bad_price, table.attrs["notes"], columns, "price")


def read_supplier_stock(path, sku_column, stock_column, plus_means_minimum=False,
                        in_stock_quantity=None, sheet=None, header_row="auto",
                        expected_columns=None, price_column=None):
    """Read supplier stock values independently from prices."""
    table = _safe_read_supplier_table(path, sheet=sheet, header_row=header_row)
    columns = [c for c in table.columns if c not in META_COLUMNS]
    check_expected_columns(columns, expected_columns)
    require_columns(table, (sku_column, stock_column), "supplier file")
    rejected, skipped, usable = [], [], []
    quantities, bad_stock = {}, set()
    for row, cells in zip(table.index, table.to_dict("records")):
        if price_column and _is_category_or_note(cells, sku_column, price_column):
            skipped.append(Rejected(row, cells, "Category or note row."))
            continue
        sku = clean_sku(cells[sku_column])
        if not sku:
            rejected.append(Rejected(row, cells, "The SKU is blank."))
            continue
        if is_scientific(sku):
            rejected.append(Rejected(row, cells, "The SKU is in scientific notation (Excel damage)."))
            continue
        qty, reason = parse_stock(
            cells[stock_column], plus_means_minimum=plus_means_minimum, in_stock_quantity=in_stock_quantity,
        )
        if reason is not None:
            rejected.append(Rejected(row, cells, reason))
            bad_stock.add(sku)
            continue
        usable.append((StockItem(row, sku, qty), cells))
        quantities.setdefault(sku, set()).add(qty)
    return _finalize_supplier(usable, rejected, skipped, quantities, bad_stock, table.attrs["notes"], columns, "stock value")
