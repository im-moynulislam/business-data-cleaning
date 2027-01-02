"""Read a supplier price file into accepted items and rejected rows.

Every row of the table ends up in exactly one of the two. A price is never
guessed, and reasons never contain cell values."""

from decimal import Decimal
from typing import NamedTuple

from cleaner.io.readers import read_table
from cleaner.shopify.export_read import clean_sku, is_scientific, parse_price, require_columns


class Item(NamedTuple):
    row: int
    sku: str
    price: Decimal


class Rejected(NamedTuple):
    row: int
    cells: dict  # all original cells, column name -> text
    reason: str


class SupplierData(NamedTuple):
    accepted: list
    rejected: list
    notes: list  # what the reader wants the person to know (skipped lines, sheets)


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
    if price == 0:
        return "The price is zero."
    return None


def read_supplier(path, sku_column, price_column):
    """Read the supplier file. Title lines above the column names are skipped."""
    table = read_table(path, options={"header_row": "auto"})
    require_columns(table, (sku_column, price_column), "supplier file")
    rejected, usable = [], []
    prices = {}  # SKU -> the different prices it has in usable rows
    bad_price = set()  # SKUs with at least one row whose price cannot be used
    for row, cells in zip(table.index, table.to_dict("records")):
        sku, price_text = clean_sku(cells[sku_column]), cells[price_column].strip(" ")
        reason = _why_rejected(sku, price_text)
        if reason:
            rejected.append(Rejected(row, cells, reason))
            if sku.strip() and not is_scientific(sku):  # so the price was the fault
                bad_price.add(sku)
            continue
        item = Item(row, sku, parse_price(price_text))
        usable.append((item, cells))
        prices.setdefault(sku, set()).add(item.price)

    accepted, seen = [], set()
    for item, cells in usable:
        if item.sku in bad_price:
            rejected.append(Rejected(item.row, cells, "Another row of this SKU has a bad price."))
        elif len(prices[item.sku]) > 1:
            rejected.append(Rejected(item.row, cells, "The same SKU has different prices."))
        elif item.sku in seen:
            rejected.append(Rejected(item.row, cells, "Repeated row: the same SKU and price appear above."))
        else:
            accepted.append(item)
            seen.add(item.sku)
    return SupplierData(accepted, sorted(rejected, key=lambda r: r.row), table.attrs["notes"])
