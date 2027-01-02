"""Match supplier stock quantities against a Shopify product export.

Stock is parsed and rejected independently from prices so a bad stock value
never rejects a good price and vice versa. Reasons never contain cell values."""

import re
from typing import NamedTuple

from cleaner.errors import CleanerError
from cleaner.shopify.export_read import clean_sku, is_scientific, require_columns
from cleaner.shopify.match import MatchResult
from cleaner.shopify.supplier_read import (
    WHOLE_NUMBER,
    parse_stock,
    read_supplier_stock,
)

SIGNED_WHOLE = re.compile(r"-?(?:[0-9]+|[1-9][0-9]{0,2}(?:,[0-9]{3})+)")

__all__ = [
    "StockMatchResult",
    "match_stock",
    "merge_stock_into_match",
    "parse_in_stock_quantity",
    "parse_stock",
    "read_supplier_stock",
]


class StockMatchResult(NamedTuple):
    rows_by_row: dict  # store_row (int) -> {"old_stock", "new_stock", "stock_status", "reason"}
    rows_by_sku: dict  # sku -> same dict
    new_items: list  # StockItem rows not present in the store export
    changed_stock: dict  # store_row (int) -> int new_qty
    changed_handles: set
    counts: dict  # stock_status -> int


def parse_in_stock_quantity(text):
    """Parse --in-stock-quantity as a non-negative whole number."""
    cleaned = str(text).strip()
    if not WHOLE_NUMBER.fullmatch(cleaned):
        raise CleanerError("The --in-stock-quantity value must be a non-negative whole number.")
    return int(cleaned.replace(",", ""))


def _parse_export_qty(text):
    cleaned = text.strip(" ")
    if not SIGNED_WHOLE.fullmatch(cleaned):
        return None
    return int(cleaned.replace(",", ""))


def _rejected_stock_reasons(stock_data, sku_column):
    reasons = {}
    for rej in stock_data.rejected:
        sku = clean_sku(rej.cells.get(sku_column, ""))
        if not sku:
            continue
        existing = reasons.get(sku)
        if existing is None or (existing.startswith("Another row") and not rej.reason.startswith("Another row")):
            reasons[sku] = rej.reason
    return reasons


def match_stock(export, stock_data, sku_column):
    """Compare export inventory quantities to supplier stock on exact SKU."""
    require_columns(export.table, ("Variant Inventory Tracker", "Variant Inventory Qty"), "Shopify export")
    accepted_by_sku = {item.sku: item for item in stock_data.accepted}
    rejected_by_sku = _rejected_stock_reasons(stock_data, sku_column)

    sku_counts, hold_reason = {}, {}
    for variant in export.variants:
        if variant.sku:
            sku_counts[variant.sku] = sku_counts.get(variant.sku, 0) + 1
        tracker = export.table.loc[variant.row, "Variant Inventory Tracker"].strip()
        qty_val = _parse_export_qty(export.table.loc[variant.row, "Variant Inventory Qty"])
        if tracker != "shopify":
            hold_reason.setdefault(variant.handle, "Another variant of this product is not tracked by Shopify.")
        elif variant.sku and is_scientific(variant.sku):
            hold_reason.setdefault(variant.handle, "Another variant of this product has a SKU in scientific notation.")
        elif qty_val is None:
            hold_reason.setdefault(variant.handle, "Another variant of this product has a non-whole-number quantity.")

    rows_by_row, rows_by_sku = {}, {}
    changed_stock, changed_handles, store_skus = {}, set(), set()
    counts = {s: 0 for s in ("changed", "same", "new", "missing", "blocked")}

    for variant in export.variants:
        if variant.sku:
            store_skus.add(variant.sku)
        raw_qty = export.table.loc[variant.row, "Variant Inventory Qty"]
        old_qty = _parse_export_qty(raw_qty)
        old_text = str(old_qty) if old_qty is not None else raw_qty
        tracker = export.table.loc[variant.row, "Variant Inventory Tracker"].strip()

        reason = None
        if not variant.sku:
            reason = "The SKU is blank."
        elif is_scientific(variant.sku):
            reason = "The SKU is in scientific notation (Excel damage)."
        elif sku_counts[variant.sku] > 1:
            reason = "The SKU is used on more than one variant."
        elif tracker != "shopify":
            reason = "Variant inventory tracker is not shopify."
        elif old_qty is None:
            reason = "The export quantity is not a whole number."
        elif variant.handle in hold_reason:
            reason = hold_reason[variant.handle]
        elif variant.sku in rejected_by_sku:
            reason = f"Supplier stock was rejected: {rejected_by_sku[variant.sku]}"

        if reason is not None:
            entry = {"old_stock": old_text, "new_stock": "", "stock_status": "blocked", "reason": reason}
        elif variant.sku not in accepted_by_sku:
            entry = {"old_stock": old_text, "new_stock": "", "stock_status": "missing", "reason": ""}
        else:
            item = accepted_by_sku[variant.sku]
            status = "same" if old_qty == item.qty else "changed"
            if status == "changed":
                changed_stock[variant.row] = item.qty
                changed_handles.add(variant.handle)
            entry = {"old_stock": old_text, "new_stock": str(item.qty), "stock_status": status, "reason": ""}

        rows_by_row[variant.row] = entry
        if variant.sku:
            rows_by_sku[variant.sku] = entry
        counts[entry["stock_status"]] += 1

    new_items = [item for item in stock_data.accepted if item.sku not in store_skus]
    counts["new"] = len(new_items)
    return StockMatchResult(rows_by_row, rows_by_sku, new_items, changed_stock, changed_handles, counts)


def merge_stock_into_match(match_result, stock_match):
    """Return a MatchResult whose differences rows include old_stock, new_stock, stock_status."""
    new_by_sku = {item.sku: item for item in stock_match.new_items}
    seen_new_skus, differences = set(), []

    for row in match_result.differences:
        updated = dict(row)
        store_row = updated["store_row"]
        if store_row in stock_match.rows_by_row:
            info = stock_match.rows_by_row[store_row]
            updated.update(old_stock=info["old_stock"], new_stock=info["new_stock"], stock_status=info["stock_status"])
            why = info["reason"]
            if why and why not in updated["reason"]:
                updated["reason"] = "; ".join(filter(None, [updated["reason"], f"Stock: {why}"]))
        elif updated["sku"] in new_by_sku:
            item = new_by_sku[updated["sku"]]
            seen_new_skus.add(item.sku)
            updated.update(old_stock="", new_stock=str(item.qty), stock_status="new")
        else:
            updated.update(old_stock="", new_stock="", stock_status="")
        differences.append(updated)

    counts = dict(match_result.counts)
    for item in stock_match.new_items:
        if item.sku not in seen_new_skus:
            counts["new"] = counts.get("new", 0) + 1
            differences.append({
                "status": "new", "sku": item.sku, "handle": "", "option": "",
                "old_price": "", "new_price": "", "change_percent": "", "reason": "",
                "store_row": "", "supplier_row": item.row,
                "old_stock": "", "new_stock": str(item.qty), "stock_status": "new",
            })

    return MatchResult(
        differences=differences, changed_prices=match_result.changed_prices,
        changed_handles=match_result.changed_handles, counts=counts,
        held=match_result.held, approved_count=match_result.approved_count,
        stale_approvals=match_result.stale_approvals,
    )
