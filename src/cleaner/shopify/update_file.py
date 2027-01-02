"""Write and verify Shopify price and stock update CSV files.

Only products with at least one changed variant are included, with every
variant row in export order. Values are copied verbatim from the original
export except changed prices (2 decimals) or changed stock quantities."""

import csv
from pathlib import Path

from cleaner.errors import CleanerError
from cleaner.shopify.match import format_price

BASE_COLUMNS = (
    "Handle", "Title", "Option1 Name", "Option1 Value", "Variant SKU", "Variant Price",
)
EXTRA_OPTION_PAIRS = (
    ("Option2 Name", "Option2 Value"),
    ("Option3 Name", "Option3 Value"),
)


def _select_columns(table, included_variants, value_column="Variant Price"):
    columns = ["Handle", "Title", "Option1 Name", "Option1 Value"]
    for name_col, val_col in EXTRA_OPTION_PAIRS:
        if name_col in table.columns and val_col in table.columns:
            used = any(
                table.loc[v.row, name_col].strip() or table.loc[v.row, val_col].strip()
                for v in included_variants
            )
            if used:
                columns.extend([name_col, val_col])
    columns.extend(["Variant SKU", value_column])
    return columns


def _verify_file(path, export, columns, expected_variants, expected_values, value_column, label):
    """Read back a written update file and confirm every variant and cell."""
    path = Path(path)
    try:
        with open(path, "r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader, None)
            rows = list(reader)
    except OSError as error:
        path.unlink(missing_ok=True)
        raise CleanerError(f"Could not read back the {label} update file to verify it.") from error

    if header != list(columns):
        path.unlink(missing_ok=True)
        raise CleanerError(f"{label.capitalize()} update verification failed: header columns do not match.")
    if len(rows) != len(expected_variants):
        path.unlink(missing_ok=True)
        raise CleanerError(
            f"{label.capitalize()} update verification failed: expected {len(expected_variants)} rows, found {len(rows)}."
        )

    for written_row, variant in zip(rows, expected_variants):
        if len(written_row) != len(columns):
            path.unlink(missing_ok=True)
            raise CleanerError(f"{label.capitalize()} update verification failed: wrong number of columns in a row.")
        for col, written_val in zip(columns, written_row):
            if col == value_column and variant.row in expected_values:
                target = expected_values[variant.row]
            else:
                target = export.table.loc[variant.row, col]
            if written_val != target:
                path.unlink(missing_ok=True)
                raise CleanerError(f"{label.capitalize()} update verification failed: a cell does not match the export.")


def verify_update_file(path, export, columns, expected_variants, expected_prices):
    """Read back the written price update file and confirm every variant and cell."""
    formatted = {key: format_price(val) for key, val in expected_prices.items()}
    _verify_file(path, export, columns, expected_variants, formatted, "Variant Price", "price")


def _write_update(path, export, changed_handles, changed_map, value_column, formatter, label):
    path = Path(path)
    if not changed_handles:
        return None
    included_variants = [v for v in export.variants if v.handle in changed_handles]
    if not included_variants:
        return None

    columns = _select_columns(export.table, included_variants, value_column=value_column)
    expected_values = {
        v.row: formatter(changed_map[v.row])
        for v in included_variants
        if v.row in changed_map
    }
    try:
        with open(path, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(columns)
            for variant in included_variants:
                out_row = [
                    expected_values[variant.row]
                    if col == value_column and variant.row in expected_values
                    else export.table.loc[variant.row, col]
                    for col in columns
                ]
                writer.writerow(out_row)

        _verify_file(path, export, columns, included_variants, expected_values, value_column, label)
    except BaseException:
        path.unlink(missing_ok=True)  # a partial file would delete variants on import
        raise
    return path


def write_price_update(path, export, match_result):
    """Write price_update.csv (UTF-8 without BOM, LF) and verify it."""
    return _write_update(
        path, export, match_result.changed_handles, match_result.changed_prices,
        "Variant Price", format_price, "price",
    )


def write_stock_update(path, export, stock_match):
    """Write stock_update.csv (UTF-8 without BOM, LF) and verify it."""
    return _write_update(
        path, export, stock_match.changed_handles, stock_match.changed_stock,
        "Variant Inventory Qty", str, "stock",
    )
