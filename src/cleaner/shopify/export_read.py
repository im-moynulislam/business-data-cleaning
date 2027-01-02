"""Read a Shopify product export: the table as it is, its variants and its problems.

Problem reasons never contain cell values, so they are safe to log."""

import re
from decimal import Decimal
from typing import NamedTuple

import pandas as pd

from cleaner.errors import CleanerError
from cleaner.io.readers import read_table

REQUIRED = ("Handle", "Title", "Option1 Name", "Option1 Value", "Variant SKU", "Variant Price")
BARCODE_COLUMNS = ("Variant Barcodes", "Variant Barcode")
# Digits, optional correct thousands commas, optional 1 or 2 decimals.
PRICE = re.compile(r"(?:[0-9]+|[1-9][0-9]{0,2}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?")
# What Excel leaves of a long number: 2E+12, 2.00001E+12.
SCIENTIFIC = re.compile(r"'?[0-9]+(?:[.,][0-9]+)?[Ee]\+[0-9]+")


class Variant(NamedTuple):
    row: int
    handle: str
    title: str
    option_name: str
    option_value: str
    sku: str
    price: Decimal | None


class Problem(NamedTuple):
    row: int
    reason: str


class ExportData(NamedTuple):
    table: pd.DataFrame
    variants: list
    problems: list


def parse_price(text):
    """The price as a Decimal, or None when the text is not in an accepted form."""
    text = text.strip(" ")
    if not PRICE.fullmatch(text):
        return None
    return Decimal(text.replace(",", ""))


def clean_sku(text):
    """Surrounding spaces only: letter case and zeros are part of the SKU."""
    return text.strip(" ")


def is_scientific(text):
    return bool(SCIENTIFIC.fullmatch(text.strip()))


def require_columns(table, names, what):
    missing = [name for name in names if name not in table.columns]
    if missing:
        raise CleanerError(f"The {what} is missing these columns: {', '.join(missing)}.")


def read_export(path):
    """Read a product export. Rows keep their file row number as the table index."""
    table = read_table(path)
    require_columns(table, REQUIRED, "Shopify export")
    barcode_columns = [name for name in BARCODE_COLUMNS if name in table.columns]
    products = {}  # handle -> (title, option name) from the product's first row
    variants, problems = [], []
    for row, cells in zip(table.index, table.to_dict("records")):
        handle, option_value = cells["Handle"], cells["Option1 Value"]
        sku, price_text = clean_sku(cells["Variant SKU"]), cells["Variant Price"]
        title, option_name = products.setdefault(handle, (cells["Title"], cells["Option1 Name"]))
        for name in barcode_columns:
            if any(is_scientific(part) for part in re.split("[,;]", cells[name])):
                problems.append(Problem(row, "The barcode is in scientific notation (Excel damage)."))
        blank_variant = not any(v.strip() for v in (option_value, sku, price_text))
        if handle.strip() and blank_variant:
            continue  # an extra image row
        if not handle.strip():
            problems.append(Problem(row, "The handle is blank, so the row was not read as a variant."))
            continue
        price = parse_price(price_text)
        if not sku.strip():
            problems.append(Problem(row, "The SKU is blank."))
        elif is_scientific(sku):
            problems.append(Problem(row, "The SKU is in scientific notation (Excel damage)."))
        if price is None:
            problems.append(Problem(row, "The price is blank or not a readable price."))
        variants.append(Variant(row, handle, title, option_name, option_value, sku, price))

    counts = {}
    for variant in variants:
        counts[variant.sku] = counts.get(variant.sku, 0) + 1
    problems += [Problem(v.row, "The SKU is used on more than one variant.")
                 for v in variants if v.sku.strip() and counts[v.sku] > 1]
    return ExportData(table, variants, sorted(problems, key=lambda p: p.row))
