"""Command line for matching a Shopify export against a supplier price/stock file.

Usage:
    python -m cleaner.shopify --export FILE --supplier FILE \
        --sku-column NAME --price-column NAME \
        [--stock-column NAME] [--plus-means-minimum] [--in-stock-quantity N] \
        [--sheet NAME|all] [--header-row auto|N] \
        [--supplier-settings FILE.json] [--save-supplier-settings FILE.json] \
        [--max-change 20] [--approvals FILE] [--out output]

    python -m cleaner.shopify --job FOLDER --export NAME --supplier NAME \
        --supplier-settings FILE.json [--approvals FILE] [--max-change 20]
    python -m cleaner.shopify --job FOLDER --approve
"""

import argparse
import sys

from cleaner.errors import CleanerError
from cleaner.io.writers import new_run_folder
from cleaner.shopify.export_read import read_export
from cleaner.shopify.job import approve_shopify_job, run_shopify_job
from cleaner.shopify.match import match_prices
from cleaner.shopify.report import (
    print_counts, write_differences, write_held_changes, write_rejected, write_skipped, write_summary,
)
from cleaner.shopify.safe_errors import no_cell_values
from cleaner.shopify.safety import (
    DEFAULT_MAX_CHANGE, apply_safety, parse_max_change, read_approvals,
)
from cleaner.shopify.stock import (
    match_stock, merge_stock_into_match, parse_in_stock_quantity, read_supplier_stock,
)
from cleaner.shopify.supplier_read import read_supplier
from cleaner.shopify.supplier_settings import (
    load_supplier_settings, parse_header_row, save_supplier_settings,
)
from cleaner.shopify.update_file import write_price_update, write_stock_update


def _build_parser():
    parser = argparse.ArgumentParser(
        description="Match a Shopify product export to a supplier price/stock file by SKU.",
    )
    parser.add_argument("--job", help="Private RowMend job folder")
    parser.add_argument("--approve", action="store_true", help="Copy approved job outputs to deliver/")
    parser.add_argument("--export", help="Path to export CSV/XLSX (or filename inside job input/)")
    parser.add_argument("--supplier", help="Path to supplier CSV/XLSX (or filename inside job input/)")
    parser.add_argument("--sku-column", help="SKU column name in the supplier file")
    parser.add_argument("--price-column", help="Price column name in the supplier file")
    parser.add_argument("--stock-column", help="Optional stock column name in the supplier file")
    parser.add_argument("--sheet", help="Excel sheet name, or 'all'")
    parser.add_argument("--header-row", help="Header row number or 'auto'")
    parser.add_argument("--plus-means-minimum", action="store_true", default=None,
                        help="Accept stock values like 10+ as 10")
    parser.add_argument("--in-stock-quantity", help="Optional whole number to use for 'in stock'")
    parser.add_argument("--supplier-settings", help="Load supplier file settings from JSON")
    parser.add_argument("--save-supplier-settings", help="Save the supplier settings used to JSON")
    parser.add_argument("--max-change", default=str(DEFAULT_MAX_CHANGE),
                        help="Hold price changes above this percent (default: 20)")
    parser.add_argument("--approvals", help="Optional CSV of previously held changes with approve=yes")
    parser.add_argument("--out", default="output", help="Output base folder (default: output)")
    return parser


def _resolve_settings(args):
    loaded = load_supplier_settings(args.supplier_settings) if args.supplier_settings else {}
    sku_column = args.sku_column or loaded.get("sku_column")
    price_column = args.price_column or loaded.get("price_column")
    if not sku_column or not price_column:
        raise CleanerError("Both --sku-column and --price-column are required (or set in --supplier-settings).")
    stock_column = args.stock_column if args.stock_column is not None else loaded.get("stock_column")
    sheet = args.sheet if args.sheet is not None else loaded.get("sheet")
    header_row = parse_header_row(
        args.header_row if args.header_row is not None else loaded.get("header_row", "auto")
    )
    plus_means_minimum = (
        args.plus_means_minimum if args.plus_means_minimum is not None
        else bool(loaded.get("plus_means_minimum", False))
    )
    in_stock_qty = (
        parse_in_stock_quantity(args.in_stock_quantity)
        if args.in_stock_quantity is not None else loaded.get("in_stock_quantity")
    )
    return {
        "sku_column": sku_column, "price_column": price_column, "stock_column": stock_column,
        "sheet": sheet, "header_row": header_row, "plus_means_minimum": plus_means_minimum,
        "in_stock_quantity": in_stock_qty, "expected_columns": loaded.get("columns"),
    }


def _run_job_mode(args):
    if args.approve:
        approve_shopify_job(args.job)
        return 0
    if not args.export or not args.supplier or not args.supplier_settings:
        raise CleanerError("Job mode requires --export, --supplier and --supplier-settings (or --approve).")
    overrides = {
        "sku_column": args.sku_column, "price_column": args.price_column,
        "stock_column": args.stock_column, "sheet": args.sheet,
        "header_row": args.header_row, "plus_means_minimum": args.plus_means_minimum,
        "in_stock_quantity": args.in_stock_quantity,
    }
    return run_shopify_job(
        args.job, args.export, args.supplier, args.supplier_settings,
        max_change=args.max_change, approvals_file=args.approvals, overrides=overrides,
    )


def main(argv=None):
    args = _build_parser().parse_args(argv)
    try:
        if args.approve and not args.job:
            raise CleanerError("--approve needs --job FOLDER.")
        if args.job:
            return _run_job_mode(args)
        if not args.export or not args.supplier:
            raise CleanerError("Both --export and --supplier are required.")
        cfg = _resolve_settings(args)
        max_change = parse_max_change(args.max_change)
        with no_cell_values("approvals file"):
            approvals = read_approvals(args.approvals) if args.approvals else None
        with no_cell_values("Shopify export"):
            export = read_export(args.export)
        supplier = read_supplier(
            args.supplier, cfg["sku_column"], cfg["price_column"],
            sheet=cfg["sheet"], header_row=cfg["header_row"],
            expected_columns=cfg["expected_columns"],
        )
        raw_result = match_prices(export, supplier, cfg["sku_column"])
        result = apply_safety(raw_result, export, max_change=max_change, approvals=approvals)
        stock_data, stock_match = None, None
        if cfg["stock_column"]:
            stock_data = read_supplier_stock(
                args.supplier, cfg["sku_column"], cfg["stock_column"],
                plus_means_minimum=cfg["plus_means_minimum"],
                in_stock_quantity=cfg["in_stock_quantity"],
                sheet=cfg["sheet"], header_row=cfg["header_row"],
                expected_columns=cfg["expected_columns"], price_column=cfg["price_column"],
            )
            stock_match = match_stock(export, stock_data, cfg["sku_column"])
            result = merge_stock_into_match(result, stock_match)
        if args.save_supplier_settings:
            save_supplier_settings(args.save_supplier_settings, {
                "sku_column": cfg["sku_column"], "price_column": cfg["price_column"],
                "stock_column": cfg["stock_column"], "sheet": cfg["sheet"],
                "header_row": cfg["header_row"], "plus_means_minimum": cfg["plus_means_minimum"],
                "in_stock_quantity": cfg["in_stock_quantity"], "columns": supplier.columns,
            })
        folder = new_run_folder(args.out, "shopify")
        updated_file = write_price_update(folder / "price_update.csv", export, result)
        stock_file = write_stock_update(folder / "stock_update.csv", export, stock_match) if stock_match else None
        write_differences(folder / "differences.csv", result, include_stock=stock_match is not None)
        write_held_changes(folder / "held_changes.csv", result)
        write_rejected(folder / "rejected.csv", supplier, stock_data=stock_data)
        write_skipped(folder / "skipped_rows.csv", supplier)
        write_summary(
            folder / "summary.txt", result, supplier, updated_file,
            stock_match=stock_match, stock_file=stock_file,
            stock_rejected=len(stock_data.rejected) if stock_data is not None else 0,
        )
    except CleanerError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except PermissionError as error:
        print(f"Error: No permission ({error}). Is the file open in Excel?", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Error: a file could not be read or written ({type(error).__name__}).", file=sys.stderr)
        return 1
    except Exception as error:  # the text of an unexpected error could hold cell values
        print(f"Error: unexpected problem ({type(error).__name__}). Do not use this run's files.", file=sys.stderr)
        return 1

    print_counts(result, supplier, updated_file, stock_data, stock_match, stock_file)
    return 0


if __name__ == "__main__":
    sys.exit(main())
