"""Match Shopify export variants to supplier prices by exact SKU.

Surrounding spaces on SKUs are ignored; letter case and leading zeros are
preserved. Money is always Decimal. Problem reasons never contain cell values."""

from decimal import Decimal, ROUND_HALF_UP
from typing import NamedTuple

from cleaner.shopify.export_read import clean_sku, is_scientific

DIFFERENCE_COLUMNS = (
    "status", "sku", "handle", "option", "old_price", "new_price",
    "change_percent", "reason", "store_row", "supplier_row",
)
TWO_DECIMALS = Decimal("0.01")
HUNDRED = Decimal("100")


class MatchResult(NamedTuple):
    differences: list  # list of dicts with DIFFERENCE_COLUMNS keys
    changed_prices: dict  # store_row (int) -> Decimal new_price
    changed_handles: set  # handles with >= 1 changed variant and not held out
    counts: dict  # status -> int
    held: list = []  # list of dicts with HELD_COLUMNS keys
    approved_count: int = 0
    stale_approvals: int = 0


def format_price(value):
    """Format a Decimal price with exactly 2 decimal places."""
    return f"{value.quantize(TWO_DECIMALS, rounding=ROUND_HALF_UP):.2f}"


def _format_percent(old_price, new_price):
    if old_price is None or old_price == 0 or new_price is None:
        return ""
    pct = (new_price - old_price) / old_price * HUNDRED
    return f"{pct.quantize(TWO_DECIMALS, rounding=ROUND_HALF_UP):.2f}"


def _option_text(table, variant):
    parts = []
    for col in ("Option1 Value", "Option2 Value", "Option3 Value"):
        if col in table.columns:
            val = table.loc[variant.row, col].strip()
            if val:
                parts.append(val)
    return " / ".join(parts) if parts else variant.option_value


def _rejected_reasons_by_sku(supplier, sku_column):
    reasons = {}
    for rej in supplier.rejected:
        sku = clean_sku(rej.cells.get(sku_column, ""))
        if not sku:
            continue
        existing = reasons.get(sku)
        if existing is None:
            reasons[sku] = rej.reason
        elif existing.startswith("Another row") and not rej.reason.startswith("Another row"):
            reasons[sku] = rej.reason
    return reasons


def _make_row(status, sku, handle, option, old_price, new_price, change_percent, reason, store_row, supplier_row):
    return {
        "status": status,
        "sku": sku,
        "handle": handle,
        "option": option,
        "old_price": old_price,
        "new_price": new_price,
        "change_percent": change_percent,
        "reason": reason,
        "store_row": store_row,
        "supplier_row": supplier_row,
    }


def match_prices(export, supplier, sku_column):
    """Compare export variants to supplier items on exact SKU (spaces trimmed)."""
    accepted_by_sku = {item.sku: item for item in supplier.accepted}
    rejected_by_sku = _rejected_reasons_by_sku(supplier, sku_column)

    sku_counts = {}
    for variant in export.variants:
        if variant.sku:
            sku_counts[variant.sku] = sku_counts.get(variant.sku, 0) + 1

    # Products where any variant has an unreadable price or scientific-notation SKU.
    hold_reason_by_handle = {}
    for variant in export.variants:
        if variant.price is None:
            hold_reason_by_handle.setdefault(
                variant.handle, "Another variant of this product has an unreadable price.",
            )
        elif variant.sku and is_scientific(variant.sku):
            hold_reason_by_handle.setdefault(
                variant.handle, "Another variant of this product has a SKU in scientific notation.",
            )

    differences = []
    changed_prices = {}
    changed_handles = set()
    store_skus = set()

    for variant in export.variants:
        if variant.sku:
            store_skus.add(variant.sku)
        raw_price = export.table.loc[variant.row, "Variant Price"]
        old_text = format_price(variant.price) if variant.price is not None else raw_price
        option = _option_text(export.table, variant)

        reason = None
        if not variant.sku:
            reason = "The SKU is blank."
        elif is_scientific(variant.sku):
            reason = "The SKU is in scientific notation (Excel damage)."
        elif sku_counts[variant.sku] > 1:
            reason = "The SKU is used on more than one variant."
        elif variant.price is None:
            reason = "The price is blank or not a readable price."
        elif variant.handle in hold_reason_by_handle:
            reason = hold_reason_by_handle[variant.handle]
        elif variant.sku in rejected_by_sku:
            reason = f"Supplier row was rejected: {rejected_by_sku[variant.sku]}"

        if reason is not None:
            differences.append(_make_row(
                "blocked", variant.sku, variant.handle, option,
                old_text, "", "", reason, variant.row, "",
            ))
            continue

        item = accepted_by_sku.get(variant.sku)
        if item is None:
            differences.append(_make_row(
                "missing", variant.sku, variant.handle, option,
                old_text, "", "", "", variant.row, "",
            ))
            continue

        new_text = format_price(item.price)
        if variant.price == item.price:
            differences.append(_make_row(
                "same", variant.sku, variant.handle, option,
                old_text, new_text, "", "", variant.row, item.row,
            ))
        else:
            changed_prices[variant.row] = item.price
            changed_handles.add(variant.handle)
            pct = _format_percent(variant.price, item.price)
            differences.append(_make_row(
                "changed", variant.sku, variant.handle, option,
                old_text, new_text, pct, "", variant.row, item.row,
            ))

    for item in supplier.accepted:
        if item.sku not in store_skus:
            differences.append(_make_row(
                "new", item.sku, "", "", "", format_price(item.price), "", "", "", item.row,
            ))

    counts = {status: 0 for status in ("changed", "same", "new", "missing", "blocked")}
    for row in differences:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return MatchResult(differences, changed_prices, changed_handles, counts)
