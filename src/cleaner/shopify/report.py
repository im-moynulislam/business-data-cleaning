"""Write human-readable Shopify update reports: differences, held, rejected, summary.

Report CSVs use UTF-8 with BOM (utf-8-sig) and escape cells starting with
= + - @ (except plain numbers) to prevent spreadsheet formula injection."""

import csv
import re
from pathlib import Path

from cleaner.shopify.match import DIFFERENCE_COLUMNS
from cleaner.shopify.safety import HELD_COLUMNS

STOCK_DIFF_COLUMNS = ("old_stock", "new_stock", "stock_status")
FORMULA_PREFIXES = ("=", "+", "-", "@")
PLAIN_NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")


def escape_formula(value):
    """Prefix spreadsheet-formula text with an apostrophe, leaving plain numbers."""
    text = "" if value is None else str(value)
    if text.startswith(FORMULA_PREFIXES) and not PLAIN_NUMBER.fullmatch(text):
        return "'" + text
    return text


def write_differences(path, match_result, include_stock=False):
    """Write differences.csv (utf-8-sig, LF) with formula protection."""
    path = Path(path)
    columns = DIFFERENCE_COLUMNS + (STOCK_DIFF_COLUMNS if include_stock else ())
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        for row in match_result.differences:
            writer.writerow([escape_formula(row.get(col, "")) for col in columns])
    return path


def write_held_changes(path, match_result):
    """Write held_changes.csv (utf-8-sig, LF) with blank approve column."""
    path = Path(path)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(HELD_COLUMNS)
        for row in match_result.held:
            writer.writerow([escape_formula(row[col]) for col in HELD_COLUMNS])
    return path


def write_rejected(path, supplier, stock_data=None):
    """Write rejected.csv (utf-8-sig, LF) with original supplier cells."""
    path = Path(path)
    entries = [("price", rej) for rej in supplier.rejected]
    if stock_data is not None:
        entries.extend(("stock", rej) for rej in stock_data.rejected)

    extra_cols = []
    for _, rej in entries:
        for key in rej.cells:
            if key not in extra_cols:
                extra_cols.append(key)

    if stock_data is None:
        columns = ["supplier_row", "reason", *extra_cols]
    else:
        columns = ["kind", "supplier_row", "reason", *extra_cols]

    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow([escape_formula(col) for col in columns])
        for kind, rej in entries:
            row = [rej.row, escape_formula(rej.reason)]
            if stock_data is not None:
                row.insert(0, kind)
            row.extend(escape_formula(rej.cells.get(col, "")) for col in extra_cols)
            writer.writerow(row)
    return path


def write_skipped(path, supplier):
    """Write skipped_rows.csv (utf-8-sig, LF) with category and note rows."""
    path = Path(path)
    extra_cols = []
    for item in supplier.skipped:
        for key in item.cells:
            if key not in extra_cols:
                extra_cols.append(key)
    columns = ["supplier_row", "reason", *extra_cols]
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow([escape_formula(col) for col in columns])
        for item in supplier.skipped:
            row = [item.row, escape_formula(item.reason)]
            row.extend(escape_formula(item.cells.get(col, "")) for col in extra_cols)
            writer.writerow(row)
    return path


def write_summary(path, match_result, supplier, updated_file, stock_match=None, stock_file=None, stock_rejected=0):
    """Write summary.txt with counts only (no cell values)."""
    path = Path(path)
    counts = match_result.counts
    lines = [
        "Shopify price update summary",
        "",
        f"Changed: {counts.get('changed', 0)}",
        f"Held: {counts.get('held', 0)}",
        f"Approved: {match_result.approved_count}",
        f"Stale approvals ignored: {match_result.stale_approvals}",
        f"Same: {counts.get('same', 0)}",
        f"New (supplier only): {counts.get('new', 0)}",
        f"Missing (store only): {counts.get('missing', 0)}",
        f"Blocked: {counts.get('blocked', 0)}",
        f"Rejected supplier rows: {len(supplier.rejected)}",
        f"Skipped supplier rows: {len(supplier.skipped)}",
        f"Products in update file: {len(match_result.changed_handles)}",
    ]
    if updated_file is None:
        lines.append("")
        lines.append("No price changes were found, so price_update.csv was not written.")
    else:
        lines.append("")
        lines.append("Update file written and verified: price_update.csv")

    if stock_match is not None:
        sc = stock_match.counts
        lines.extend([
            "",
            "Stock update:",
            f"Stock changed: {sc.get('changed', 0)}",
            f"Stock same: {sc.get('same', 0)}",
            f"Stock new (supplier only): {sc.get('new', 0)}",
            f"Stock missing (store only): {sc.get('missing', 0)}",
            f"Stock blocked: {sc.get('blocked', 0)}",
            f"Rejected stock rows: {stock_rejected}",
            f"Products in stock update file: {len(stock_match.changed_handles)}",
        ])
        if stock_file is None:
            lines.append("No stock changes were found, so stock_update.csv was not written.")
        else:
            lines.append("Stock update file written and verified: stock_update.csv")
        lines.append(
            "Warning: sales made after the export will be overwritten, so export, run and import without delay. "
            "Stock files work for one location only."
        )

    lines.append("")
    lines.append("Import soon after making a fresh, unfiltered export.")
    if supplier.notes:
        lines.append("")
        lines.append("Notes:")
        for note in supplier.notes:
            lines.append(f"- {note}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def print_counts(result, supplier, updated_file, stock_data, stock_match, stock_file):
    """Show the counts of a run on screen (no cell values)."""
    counts = result.counts
    print(f"Changed: {counts.get('changed', 0)}")
    print(f"Held: {counts.get('held', 0)}")
    print(f"Approved: {result.approved_count}")
    if result.stale_approvals:
        print(f"Stale approvals ignored: {result.stale_approvals}")
    print(f"Same: {counts.get('same', 0)}")
    print(f"New: {counts.get('new', 0)}")
    print(f"Missing: {counts.get('missing', 0)}")
    print(f"Blocked: {counts.get('blocked', 0)}")
    print(f"Rejected supplier rows: {len(supplier.rejected)}")
    print(f"Skipped supplier rows: {len(supplier.skipped)}")
    print(f"Products in update file: {len(result.changed_handles)}")
    if updated_file is None:
        print("No price changes; price_update.csv was not written.")
    if stock_match is not None:
        print(f"Stock changed: {stock_match.counts.get('changed', 0)}")
        print(f"Stock blocked: {stock_match.counts.get('blocked', 0)}")
        print(f"Rejected stock rows: {len(stock_data.rejected)}")
        if stock_file is None:
            print("No stock changes; stock_update.csv was not written.")
