"""Safety limits, cost checks, compare-at notes and approvals for price updates.

Money is always Decimal. A change exceeding --max-change percent, from an old
price of 0, or below Cost per item is held until explicitly approved."""

from decimal import Decimal, InvalidOperation

from cleaner.errors import CleanerError
from cleaner.io.readers import read_table
from cleaner.shopify.export_read import clean_sku, parse_price, require_columns
from cleaner.shopify.match import MatchResult, format_price

DEFAULT_MAX_CHANGE = Decimal("20")
HELD_COLUMNS = (
    "approve", "sku", "handle", "option", "old_price", "new_price",
    "change_percent", "reason", "cost",
)
APPROVAL_REQUIRED = ("approve", "sku", "old_price", "new_price")
HUNDRED = Decimal("100")


def parse_max_change(text):
    """Parse --max-change as a non-negative Decimal percentage."""
    try:
        value = Decimal(str(text).strip())
    except InvalidOperation as error:
        raise CleanerError("The --max-change value must be a non-negative number.") from error
    if not value.is_finite() or value < 0:
        raise CleanerError("The --max-change value must be a non-negative number.")
    return value


def read_approvals(path):
    """Read an approvals CSV and return a list of (sku, old_price, new_price) tuples.

    Only rows where approve is 'yes' (case-insensitive, spaces trimmed) are kept.
    """
    table = read_table(path)
    require_columns(table, APPROVAL_REQUIRED, "approvals file")
    approved = []
    for cells in table.to_dict("records"):
        if cells["approve"].strip().lower() != "yes":
            continue
        sku = clean_sku(cells["sku"])
        old_price = parse_price(cells["old_price"])
        new_price = parse_price(cells["new_price"])
        if not sku or old_price is None or new_price is None:
            approved.append((None, None, None))  # counts as stale
            continue
        approved.append((sku, old_price, new_price))
    return approved


def _readable_money(table, row, col):
    if col not in table.columns:
        return None
    return parse_price(table.loc[row, col])


def _hold_reasons(old_price, new_price, cost, max_change):
    reasons = []
    if old_price == 0:
        reasons.append("Old price is zero.")
    elif abs(new_price - old_price) * HUNDRED > max_change * old_price:
        reasons.append(f"Change exceeds the {max_change}% safety limit.")
    if cost is not None and new_price < cost:
        reasons.append("New price is below cost per item.")
    return reasons


def _append_reason(existing, note):
    if not note:
        return existing
    return f"{existing}; {note}" if existing else note


def _same_sku(approved, sku):
    """True also for the apostrophe that held_changes.csv puts before = + - @."""
    return approved == sku or (sku.startswith(("=", "+", "-", "@")) and approved == "'" + sku)


def apply_safety(match_result, export, max_change=DEFAULT_MAX_CHANGE, approvals=None):
    """Apply safety limits, cost checks, compare-at notes and approvals."""
    variant_by_row = {v.row: v for v in export.variants}
    pending = list(approvals) if approvals is not None else []
    matched_approvals = set()

    differences = []
    held_rows = []
    changed_prices = {}
    changed_handles = set()
    approved_count = 0

    for row in match_result.differences:
        if row["status"] != "changed":
            differences.append(dict(row))
            continue

        updated = dict(row)
        store_row = updated["store_row"]
        variant = variant_by_row[store_row]
        old_price = variant.price
        new_price = match_result.changed_prices[store_row]
        cost = _readable_money(export.table, store_row, "Cost per item")
        compare_at = _readable_money(export.table, store_row, "Variant Compare At Price")

        if compare_at is not None and compare_at > 0 and new_price >= compare_at:
            updated["reason"] = _append_reason(
                updated["reason"], "New price is not below compare-at price.",
            )

        reasons = _hold_reasons(old_price, new_price, cost, max_change)
        if not reasons:
            changed_prices[store_row] = new_price
            changed_handles.add(variant.handle)
            differences.append(updated)
            continue

        # Check whether an explicit approval matches SKU, old price and new price.
        match_idx = None
        for idx, (a_sku, a_old, a_new) in enumerate(pending):
            if idx in matched_approvals:
                continue
            if a_sku is not None and _same_sku(a_sku, updated["sku"]) and a_old == old_price and a_new == new_price:
                match_idx = idx
                break

        reason_text = "; ".join(reasons)
        if match_idx is not None:
            matched_approvals.add(match_idx)
            approved_count += 1
            updated["reason"] = _append_reason(updated["reason"], f"Approved ({reason_text})")
            changed_prices[store_row] = new_price
            changed_handles.add(variant.handle)
            differences.append(updated)
        else:
            updated["status"] = "held"
            updated["reason"] = _append_reason(updated["reason"], reason_text)
            differences.append(updated)
            held_rows.append({
                "approve": "",
                "sku": updated["sku"],
                "handle": updated["handle"],
                "option": updated["option"],
                "old_price": updated["old_price"],
                "new_price": updated["new_price"],
                "change_percent": updated["change_percent"],
                "reason": reason_text,
                "cost": format_price(cost) if cost is not None else "",
            })

    stale_approvals = len(pending) - len(matched_approvals)
    counts = {s: 0 for s in ("changed", "held", "same", "new", "missing", "blocked")}
    for row in differences:
        counts[row["status"]] = counts.get(row["status"], 0) + 1

    return MatchResult(
        differences=differences,
        changed_prices=changed_prices,
        changed_handles=changed_handles,
        counts=counts,
        held=held_rows,
        approved_count=approved_count,
        stale_approvals=stale_approvals,
    )
