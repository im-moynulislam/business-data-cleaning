"""clean_file: the whole cleaning run, from reading to the report files."""

import re

import numpy as np
import pandas as pd

from cleaner.checks.merge import merge_duplicate_rows, review_lost_refusals, review_refused_addresses, review_refused_phones
from cleaner.checks.reference import add_reference_checks, apply_reference, load_reference, with_reference_canonical
from cleaner.checks.row_rules import run_checks
from cleaner.checks.validate import validate_rows
from cleaner.columns import match_columns
from cleaner.constants import FLAGS, REASON, REVIEW, ROW
from cleaner.errors import CleanerError
from cleaner.io.readers import read_table
from cleaner.io.writers import new_run_folder, write_excel_report
from cleaner.reports.inventory import add_inventory_checks, build_inventory, fill_missing_skus, inventory_names, inventory_rules_table, with_number_columns
from cleaner.reports.sales import add_sales_summary, build_orders_report
from cleaner.results import build_results
from cleaner.rules.column_rules import apply_column_rules, clean_cells
from cleaner.rules.date_order import resolve_date_orders, unsure_date_rows
from cleaner.rules.derive import derive_columns, derived_names
from cleaner.rules.company import apply_company_groups
from cleaner.rules.email import apply_email_domains, apply_email_typos, flag_email_typos
from cleaner.rules.percent import apply_percent
from cleaner.rules.spelling import apply_canonical
from cleaner.settings.load import safe_client_name
from cleaner.settings.validate import check_inventory_settings, check_settings, settings_warnings


def add_derived_columns(cleaned, settings, notes):
    """Columns made by the derive rules, tidied by their own column settings."""
    cleaned = derive_columns(cleaned, settings["derive"], notes)
    for column in derived_names(settings["derive"]):
        spec = settings["columns"].get(column)
        if spec and column in cleaned.columns:
            cleaned[column] = [apply_column_rules(v, spec)[0] if v.strip() else v for v in cleaned[column]]
    return cleaned


def clean_file(input_file, settings, label, output_folder="output", sheet=None, df=None):
    """Clean one file. Returns a dict with the tables and the output folder."""
    check_settings(settings)
    if df is None:
        df = read_table(input_file, sheet, settings.get("read"))
    notes = list(df.attrs.get("notes", [])) + settings_warnings(settings)

    reserved = [c for c in df.columns if c in (ROW, FLAGS, REASON, REVIEW)]
    if reserved:
        raise CleanerError(f"The file already has columns named {reserved}. Rename them and try again.")

    mapping, missing = match_columns(df.columns, settings)
    missing = [m for m in missing if m not in derived_names(settings.get("derive"))]
    if missing:
        raise CleanerError(f"The file has no column for: {missing}\nColumns in the file: {list(df.columns)}")
    renamed = df.rename(columns=mapping)
    if renamed.columns.duplicated().any():
        raise CleanerError("After applying the aliases, two columns have the same name. Check the aliases.")

    inv = settings.get("inventory")
    check_inventory_settings(settings, renamed.columns)
    if inv:
        settings = with_number_columns(settings)
    guessed_dates = unsure_date_rows(renamed, settings)
    settings, date_notes = resolve_date_orders(renamed, settings)
    notes += date_notes
    cleaned, changes = clean_cells(renamed, settings)
    reference = load_reference(settings)
    cleaned, changes = apply_canonical(cleaned, renamed, changes,
                                       with_reference_canonical(settings, reference) if reference is not None else settings)
    findings = {}
    if reference is not None:
        cleaned, changes, findings = apply_reference(cleaned, renamed, changes, settings, reference)
    cleaned, changes = apply_percent(cleaned, renamed, changes, settings)
    cleaned, changes = apply_email_domains(cleaned, renamed, changes, settings)
    cleaned, changes = apply_email_typos(cleaned, renamed, changes, settings)
    cleaned, changes = apply_company_groups(cleaned, renamed, changes, settings)
    if settings.get("derive"):
        cleaned = add_derived_columns(cleaned, settings, notes)
    held, price_ignored = {}, set()
    if inv:
        cleaned, changes = fill_missing_skus(cleaned, changes, inv)
        cleaned, changes, mismatches = inventory_names(cleaned, renamed, changes, inv)
    cleaned, changes, merged_away, conflicts = merge_duplicate_rows(cleaned, renamed, changes, settings)
    active = cleaned.drop(index=list(merged_away)) if merged_away else cleaned
    rejects, reviews, flags = validate_rows(active, settings)
    flag_email_typos(active, settings, flags)
    for column, rows in guessed_dates.items():
        for row in active.index.intersection(rows):
            flags[row].append(f"{column} could be read in either order (day or month first) and was read "
                              "day first - please check")
    add_reference_checks(findings, rejects, reviews, flags)
    run_checks(active, settings, rejects, reviews, flags)
    review_lost_refusals(active, rejects, reviews, settings)
    for row, why in merged_away.items():
        rejects[row].append(why)
    review_refused_addresses(cleaned, rejects, reviews, settings)
    review_refused_phones(cleaned, rejects, reviews, settings)
    for row, why in conflicts.items():
        reviews[row].append(why)
    if inv:
        add_inventory_checks(cleaned, inv, mismatches, rejects, reviews, flags, held, price_ignored)
    processed, review, errors = build_results(cleaned, renamed, settings, rejects, reviews, flags)
    # Only corrections visible in an output file are logged. Review rows keep
    # their safe fixes, so those fixes are logged too (applied_to says which file).
    in_cleaned = changes["source_row"].isin(processed.index)
    in_review = changes["source_row"].isin(review.index)
    changes = changes.assign(applied_to=np.where(in_cleaned, "Cleaned file", "Review file"))[in_cleaned | in_review]
    changes = changes.sort_values("source_row", kind="stable").reset_index(drop=True)
    if inv:
        stock_report, outcome = build_inventory(cleaned, processed, review, errors, settings, held, price_ignored)
        review["sku_used_for_calculation"] = [cleaned.at[row, inv["sku"]] for row in review.index]
        review["counted_in_stock"] = [outcome[row][0] for row in review.index]
        review["how_it_was_treated"] = [outcome[row][1] for row in review.index]

    values = {
        "Client": label,
        "Rows Read": len(df),
        "Cleaned Records": len(processed),
        "Needs Review": len(review),
        "Rejected Records": len(errors),
        # Records with at least one validation problem, whichever file they went to.
        "Flagged Records": len(review) + len(errors) + int((processed[FLAGS] != "").sum()),
        "Automatic Fixes": len(changes),
        "Flagged Records Means": "Records with at least one validation problem (review, rejected or flagged)",
    }
    if settings.get("summary") == "sales":
        if not {"product", "quantity", "price"} <= set(processed.columns):
            raise CleanerError("The sales summary needs columns called product, quantity and price.")
        values.update(add_sales_summary(processed, settings))
    sales_tables = {}
    if settings.get("summary") == "orders":
        sales_tables, order_values = build_orders_report(processed, review, errors, settings)
        values.update(order_values)
    if inv:
        def total(column):
            return pd.to_numeric(stock_report.get(column, pd.Series(dtype=float)), errors="coerce").sum()
        values["Products"] = len(stock_report)
        values["Total Quantity"] = round(float(total("Quantity")), 2)
        if "Estimated stock value" in stock_report:
            values["Estimated Stock Value"] = round(float(total("Estimated stock value")), 2)
        values["Products To Restock"] = (int((stock_report["Status"].str.startswith("Below")
                                                | stock_report["Status"].eq("Out of stock")).sum())
                                         if len(stock_report) else 0)
        values["Restocking Note"] = ("This report is not a verified physical stock count. "
                                      "Confirm stock before ordering.")
    if notes:
        values["Notes"] = " | ".join(notes)
    summary = pd.DataFrame({k: [v] for k, v in values.items()})

    if len(processed) + len(review) + len(errors) != len(df):
        raise CleanerError("Row count check failed (rows in != cleaned + review + rejected). Nothing was saved.")

    folder = new_run_folder(output_folder, label)
    prefix = safe_client_name(settings.get("file_prefix") or label)
    tables = {"cleaned": processed, "review": review, "errors": errors,
              "changes": changes, "summary": summary}
    for name, table in tables.items():
        # utf-8-sig so that Excel shows Bangla and other scripts correctly
        table.to_csv(folder / f"{prefix}_{name}.csv", index=False, encoding="utf-8-sig")
    sheets = {"Summary": summary, **sales_tables, "Cleaned": processed, "Review": review, "Errors": errors,
              "Changes": changes}
    for title, table in sales_tables.items():
        slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
        table.to_csv(folder / f"{prefix}_{slug}.csv", index=False, encoding="utf-8-sig")
    if inv:
        tables["inventory"] = stock_report
        stock_report.to_csv(folder / f"{prefix}_inventory.csv", index=False, encoding="utf-8-sig")
        sheets = {"Inventory Report": stock_report, **sheets, "Inventory Rules": inventory_rules_table(settings)}
    if settings.get("excel_report", True):
        write_excel_report(folder / f"{prefix}_report.xlsx", sheets, inv.get("note") if inv else None)

    return {**tables, "sales_report": sales_tables, "folder": folder, "notes": notes}
