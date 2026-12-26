"""Stock report: balances, valuation, reorder, outliers."""

from collections import Counter, defaultdict

import numpy as np
import pandas as pd

from cleaner.checks.validate import find_invalid
from cleaner.constants import CHANGE_COLUMNS, NUMBER_TYPES
from cleaner.rules.changes import merge_changes
from cleaner.rules.dates import is_standard_date
from cleaner.rules.spelling import _words, closest_key, spelling_key


IN_WORDS = ["in", "stock in", "received", "receive", "purchase", "purchased", "return", "returned"]


OUT_WORDS = ["out", "stock out", "sold", "sale", "issued", "used", "damaged", "lost"]


def with_number_columns(settings):
    """A copy of the settings where the stock quantity, price and reorder columns
    are always numbers, and an unreadable value is never skipped silently."""
    inv, columns = settings["inventory"], dict(settings["columns"])
    for key in ("quantity", "price", "reorder"):
        column = inv.get(key)
        if not column:
            continue
        spec = dict(columns.get(column, {}))
        if spec.get("type") not in NUMBER_TYPES:
            spec["type"] = "number"
        if spec.get("invalid", "ignore") == "ignore":
            spec["invalid"] = "review"
        columns[column] = spec
    return {**settings, "columns": columns}


def fill_missing_skus(cleaned, changes, inv):
    """Fill an empty SKU when its product name belongs to exactly one SKU."""
    sku, name = inv["sku"], inv.get("name")
    if not inv.get("fill_sku") or not name:
        return cleaned, changes
    known = defaultdict(dict)  # name -> {SKU ignoring capitals: first spelling}
    for s, n in zip(cleaned[sku], cleaned[name]):
        if s and n:
            known[_words(n)].setdefault(_words(s), s)
    cleaned, records = cleaned.copy(), []
    for row in cleaned.index[cleaned[sku] == ""]:
        matches = known.get(_words(cleaned.at[row, name]), {})
        if len(matches) == 1:
            value = next(iter(matches.values()))
            cleaned.at[row, sku] = value
            action = f"SKU identified from product name '{cleaned.at[row, name]}'"
            # A whitespace-only SKU may already have been logged as trimmed.
            # Keep one audit record per cell, with its original and final value.
            previous = (changes["source_row"] == row) & (changes["column"] == sku)
            if previous.any():
                changes.loc[previous, "new_value"] = value
                changes.loc[previous, "action"] = changes.loc[previous, "action"].astype(str) + "; " + action
            else:
                records.append([row, value, sku, "", value, action])
    if records:
        changes = pd.concat([changes, pd.DataFrame(records, columns=CHANGE_COLUMNS)], ignore_index=True)
    return cleaned, changes


def inventory_names(cleaned, original, changes, inv):
    """Name checks that use the SKU: (1) tidy names to the usual name of the SKU,
    (2) fill a missing SKU when the name clearly belongs to one SKU,
    (3) find records whose SKU does not belong to the name.
    Returns (cleaned, changes, {row: reason} for SKU / name mismatches)."""
    sku, name = inv["sku"], inv.get("name")
    wants = inv.get("standardise_names") or inv.get("fill_sku_majority") or inv.get("sku_name_check", "ignore") != "ignore"
    if not name or not wants:
        return cleaned, changes, {}
    cleaned, updates, mismatches = cleaned.copy(), [], {}

    # usual name of each SKU = the most common spelling of its most common name
    per_sku = defaultdict(lambda: defaultdict(Counter))
    shown = {}
    for s, n in zip(cleaned[sku], cleaned[name]):
        if s and n:
            per_sku[_words(s)][spelling_key(n)][n] += 1
            shown.setdefault(_words(s), s)
    usual = {}  # SKU -> (key of the usual name, spelling)
    for s, groups in per_sku.items():
        if sum(sum(c.values()) for c in groups.values()) < 3:
            continue
        key, counter = max(groups.items(), key=lambda kv: (sum(kv[1].values()), kv[0]))
        usual[s] = (key, sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[0][0])
    owners = defaultdict(set)  # usual name key -> SKUs that use it
    for s, (key, _) in usual.items():
        owners[key].add(s)
    owner = {k: next(iter(v)) for k, v in owners.items() if len(v) == 1}

    votes = defaultdict(Counter)  # name key -> {SKU: records}
    for s, n in zip(cleaned[sku], cleaned[name]):
        if s and n:
            votes[spelling_key(n)][_words(s)] += 1

    # (2) fill a missing SKU: most records with this product name use one SKU
    if inv.get("fill_sku_majority") and inv.get("fill_sku"):
        for row in cleaned.index[(cleaned[sku] == "") & (cleaned[name] != "")]:
            key = spelling_key(cleaned.at[row, name])
            counter = votes.get(key)  # exact name (capitals / spaces ignored); no guessing from a likeness
            if not counter:
                continue
            (top, top_n), rest = counter.most_common(1)[0], sum(counter.values()) - counter.most_common(1)[0][1]
            if top_n >= 2 and top_n / (top_n + rest) > 0.8:
                value = shown.get(top)
                if value:
                    cleaned.at[row, sku] = value
                    updates.append((row, sku, value, f"SKU identified from product name '{cleaned.at[row, name]}'"))

    # (1) tidy names, (3) find SKU / name mismatches
    for row in cleaned.index:
        s, n = _words(cleaned.at[row, sku]), cleaned.at[row, name]
        if not s or not n:
            continue
        key = spelling_key(n)
        if s in usual:
            ukey, uname = usual[s]
            if key == ukey:
                hit = ukey
            elif key in owner and owner[key] != s:
                hit = None  # this is the name of another product
            else:
                hit = closest_key(key, [ukey], cutoff=0.85)
            if hit is not None:
                if inv.get("standardise_names") and n != uname:
                    cleaned.at[row, name] = uname
                    updates.append((row, name, uname, f"product name changed to the usual name: {n} -> {uname}"))
                continue
        likeness = key if key in owner else closest_key(key, owner.keys(), cutoff=0.88)
        other = owner.get(likeness)
        if other and other != s:
            counts = votes.get(likeness, Counter())
            total = sum(counts.values())
            if total >= 3 and counts[other] / total > 0.8:
                mismatches[row] = (f"Product ID {cleaned.at[row, sku]} does not match the product name "
                                   f"'{n}' (this name is usually {shown[other]})")
    return cleaned, merge_changes(changes, updates, original), mismatches


def find_outliers(cleaned, inv):
    """{row: {"quantity": reason, "price": reason}} for values far from the usual
    value of the same product (median of its records)."""
    ratio = inv.get("outlier_ratio")
    found = defaultdict(dict)
    if not ratio:
        return found
    for key in ("quantity", "price"):
        column = inv.get(key)
        if not column:
            continue
        by_sku = defaultdict(list)
        for row, s, v in zip(cleaned.index, cleaned[inv["sku"]], cleaned[column]):
            number = _number(v)
            if s and number is not None and number > 0:
                by_sku[_words(s)].append((row, number))
        for items in by_sku.values():
            if len(items) < 5:
                continue
            usual = float(np.median([v for _, v in items]))
            for row, v in items:
                if v >= usual * ratio:
                    found[row][key] = f"Unusual {column}: {v:g} is much bigger than the usual {usual:g} for this product"
    return found


def add_inventory_checks(cleaned, inv, mismatches, rejects, reviews, flags, held, price_ignored):
    """Report SKU/name mismatches and strange quantities or prices.
    held: {row: reason} rows that must not be counted in stock.
    price_ignored: rows whose price must not be used in the stock value."""
    action = inv.get("sku_name_check", "ignore")
    if action != "ignore":
        for row, reason in mismatches.items():
            (reviews if action == "review" else flags)[row].append(reason)
            if action == "review":
                held[row] = "product ID does not match the product name"
    outliers = find_outliers(cleaned, inv)
    action = inv.get("outlier_action", "review")
    for row, found in outliers.items():
        for key, reason in found.items():
            (reviews if action == "review" else flags)[row].append(reason)
            if action == "review":
                if key == "quantity":
                    held.setdefault(row, "unusual quantity, waiting for review")
                else:
                    price_ignored.add(row)


def _number(text):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if np.isfinite(value) else None


def _date(text):
    text = str(text)
    if is_standard_date(text):
        return text
    return None


def build_inventory(cleaned, processed, review, errors, settings, held=None, price_ignored=None):
    """Return (report table, {source row: (counted Yes/No, explanation)})."""
    inv = settings["inventory"]
    mode = inv.get("rows_are", "entries")
    valuation = inv.get("valuation", "weighted") if inv.get("price") else "none"
    missing_price = inv.get("missing_price", "not_valued")
    keys = [inv["sku"]] + list(inv.get("group_by", []))
    qty_spec = dict(settings["columns"].get(inv["quantity"], {}))
    qty_spec.pop("positive", None)
    qty_spec.pop("min", None)
    bad_qty = find_invalid(cleaned[inv["quantity"]], qty_spec)
    rejected, in_review = set(errors.index), set(review.index)
    held, price_ignored = held or {}, price_ignored or set()
    once = inv.get("duplicate_entries", "count_all") == "count_once"
    seen = set()

    notes, groups, spelling = {}, defaultdict(list), {}
    for row, r in cleaned.iterrows():
        if row in rejected:
            continue
        # "ab1" and "AB1" are one product. The report shows the first spelling.
        match = tuple(_words(r[k]) for k in keys)
        key = spelling.setdefault(match, tuple(r[k] for k in keys))
        item = {
            "row": row, "qty": _number(r[inv["quantity"]]), "stock": None,
            "price": _number(r[inv["price"]]) if inv.get("price") else None,
            "level": _number(r[inv["reorder"]]) if inv.get("reorder") else None,
            "date": _date(r[inv["date"]]) if inv.get("date") else None,
            "why": None,
        }
        if item["price"] is not None and (item["price"] < 0 or row in price_ignored):
            item["price"] = None
        q = item["qty"]
        if not key[0]:
            item["why"] = "no product ID"
        elif row in held:
            item["why"] = held[row]
        elif row in in_review and not inv.get("count_review", True):
            item["why"] = "waiting for review"
        elif q is None or bad_qty[row]:
            item["why"] = "missing or invalid quantity"
        elif mode == "movements" and inv.get("direction"):
            word = _words(r[inv["direction"]])
            if q < 0:
                item["why"] = "negative quantity together with an in/out column"
            elif word in [_words(w) for w in inv.get("in_words", IN_WORDS)]:
                item["stock"] = q
            elif word in [_words(w) for w in inv.get("out_words", OUT_WORDS)]:
                item["stock"] = -q
            else:
                item["why"] = "cannot tell if this is stock in or stock out"
        elif mode == "movements":
            item["stock"] = q
        elif q < 0 and (mode == "counts" or inv.get("negative", "exclude") == "exclude"):
            item["why"] = "negative quantity"
        else:
            item["stock"] = q
        if once and item["stock"] is not None and key[0]:
            same = (_words(key[0]),) + tuple(
                _number(r[inv[k]]) if k != "date" else r[inv[k]] for k in ("date", "quantity", "price") if inv.get(k))
            if same in seen:
                item["stock"], item["why"] = None, "repeats an earlier record (same product, date, quantity and price)"
            seen.add(same)
        if (item["stock"] is not None and item["stock"] > 0 and item["price"] is None
                and valuation != "none" and missing_price == "exclude" and mode != "counts"):
            item["stock"], item["why"] = None, "missing price"
        if key[0]:
            groups[key].append(item)
        notes[row] = item

    rows = []
    for key in sorted(groups, key=lambda k: tuple(map(str, k))):
        items = groups[key]
        counted = [i for i in items if i["stock"] is not None]
        problem = None
        if mode == "counts":
            dated = [i for i in counted if i["date"]]
            for i in counted:
                if not i["date"]:
                    i["stock"], i["why"] = None, "stock count without a valid date"
            counted = []
            if dated:
                last = max(i["date"] for i in dated)
                newest = [i for i in dated if i["date"] == last]
                for i in dated:
                    if i["date"] != last:
                        i["stock"], i["why"] = None, "older stock count"
                if len({i["stock"] for i in newest}) > 1:
                    problem = "Check: different counts on the same date"
                    for i in newest:
                        i["stock"], i["why"] = None, "different counts on the same date"
                else:
                    counted = newest[-1:]
                    for i in newest[:-1]:
                        i["stock"], i["why"] = None, "same count repeated on the same date"

        units = sum(i["stock"] for i in counted)
        incoming = [i for i in counted if i["stock"] > 0]
        priced = [i for i in incoming if i["price"] is not None]
        unpriced = sum(i["stock"] for i in incoming if i["price"] is None)
        price = None
        if valuation == "weighted" and sum(i["price"] is not None for i in incoming):
            price = sum(i["stock"] * i["price"] for i in priced) / sum(i["stock"] for i in priced)
        elif valuation == "latest":
            pool = [i for i in items if i["price"] is not None and (i in incoming or mode == "counts")
                    and i["why"] not in ("waiting for review",)]
            if pool:
                price = max(pool, key=lambda i: (i["date"] or "", i["row"]))["price"]
        value, valued = None, None
        if price is not None:
            valued = max(units if missing_price == "average" or mode == "counts" else units - unpriced, 0)
            value = valued * price

        rule, level, as_of = inv.get("reorder_rule", "latest"), None, ""
        if rule == "fixed":
            level = inv.get("fixed_level")
        elif inv.get("reorder"):
            pool = [i for i in items if i["level"] is not None and i["level"] >= 0]
            if rule == "latest" and inv.get("date"):
                pool = [i for i in pool if i["date"]]
            if pool:
                best = (max(pool, key=lambda i: i["level"]) if rule == "highest"
                        else max(pool, key=lambda i: (i["date"] or "", i["row"])))
                level, as_of = best["level"], best["date"] or ""

        low = level is not None and (units <= level if inv.get("low_when") == "at_or_below" else units < level)
        if problem:
            status = problem
        elif not counted:
            status = "Check: no usable stock records"
        elif units < 0:
            status = "Check: stock is below zero"
        elif units == 0:
            status = "Out of stock"
        elif level is None:
            status = "No reorder level"
        elif low:
            status = "Below reorder level — stock not verified"
        else:
            status = "Not below reorder level — stock not verified"

        def first(column):
            if not column:
                return ""
            return next((cleaned.at[i["row"], column] for i in items if cleaned.at[i["row"], column]), "")

        def tidy(x):
            return int(x) if x is not None and float(x).is_integer() else x

        line = {"Product ID": key[0]}
        for k, v in zip(keys[1:], key[1:]):
            line[k] = v
        if inv.get("name"):
            line["Product"] = first(inv["name"])
        if inv.get("category"):
            line["Category"] = first(inv["category"])
        line["Records counted"] = len(counted)
        line["Quantity"] = tidy(units) if counted else ""
        if valuation != "none":
            label = "Weighted average price" if valuation == "weighted" else "Latest price"
            line["Units without a price"] = tidy(unpriced)
            line["Units valued"] = tidy(valued) if valued is not None else ""
            line[label] = round(price, 2) if price is not None else ""
            line["Estimated stock value"] = round(value, 2) if value is not None else ""
        if valuation != "none":
            if value is None:
                state = "Not valued"
            elif valued < units or any(i["why"] == "missing price" for i in items):
                state = "Incomplete"
            elif unpriced:
                state = "Complete (some prices estimated)"
            else:
                state = "Complete"
            line["Valuation status"] = state
        line["Reorder level"] = tidy(level) if level is not None else ""
        line["Reorder level as of"] = as_of
        line["Status"] = status
        rows.append(line)

    outcome = {}
    for row, i in notes.items():
        if i["stock"] is None:
            outcome[row] = ("No", "Not counted: " + (i["why"] or "not used"))
        elif i["price"] is None and valuation != "none" and i["stock"] > 0:
            outcome[row] = ("Yes", "Units counted; this record has no price")
        else:
            outcome[row] = ("Yes", "Counted")
    for row in rejected:
        outcome[row] = ("No", "Not counted: rejected")
    return pd.DataFrame(rows), outcome


def inventory_rules_table(settings):
    inv = settings["inventory"]
    text = {
        "entries": "Each record is a stock entry. Quantities are added together for each product.",
        "counts": "Each record is a stock count. Only the latest dated count is used for each product.",
        "movements": "Each record is stock coming in or going out. Stock = total in - total out.",
        "exclude": "Negative quantities are not counted.",
        "subtract": "Negative quantities are subtracted from stock.",
        "weighted": "Price used: weighted average of quantity and purchase price.",
        "latest": "Price used: the most recent price for the product.",
        "none": "Stock value is not calculated.",
        "not_valued": "Units without a price are counted in stock but not valued.",
        "average": "Units without a price are valued at the product's calculated price.",
        "below": "Restock needed when quantity is below the reorder level.",
        "at_or_below": "Restock needed when quantity is equal to or below the reorder level.",
    }
    mode = inv.get("rows_are", "entries")
    rules = [("What one record is", text[mode])]
    if mode == "entries":
        rules.append(("Negative quantities", text[inv.get("negative", "exclude")]))
    valuation = inv.get("valuation", "weighted") if inv.get("price") else "none"
    rules.append(("Stock value", text[valuation]))
    if valuation != "none" and mode != "counts":
        mp = inv.get("missing_price", "not_valued")
        rules.append(("Missing price", text.get(mp, "Records without a price are not counted in stock.")))
    rule = inv.get("reorder_rule", "latest")
    rules.append(("Reorder level", {"latest": "The latest non-empty reorder level for each product.",
                                    "highest": "The highest reorder level for each product.",
                                    "fixed": f"{inv.get('fixed_level')} for every product."}[rule]))
    rules.append(("Restocking", text[inv.get("low_when", "below")]))
    rules.append(("Records under review", "Counted if they have a usable quantity and product ID."
                  if inv.get("count_review", True) else "Not counted until they have been reviewed."))
    if inv.get("duplicate_entries") == "count_once":
        rules.append(("Repeated records", "A record that repeats an earlier one (same product, date, quantity "
                      "and price) is counted once."))
    if inv.get("outlier_ratio") and inv.get("outlier_action", "review") == "review":
        rules.append(("Unusual quantity or price", f"A value {inv['outlier_ratio']:g} or more times bigger than "
                      "the usual one for the product is sent to review; an unusual quantity is not counted "
                      "and an unusual price is not used in the value."))
    if inv.get("sku_name_check") == "review":
        rules.append(("Product ID and name do not match", "Sent to review and not counted in stock."))
    if inv.get("fill_sku") and inv.get("name"):
        rules.append(("Missing product ID", "Filled only when the product name matches exactly one existing ID."))
    if inv.get("note"):
        rules.append(("Note", inv["note"]))
    return pd.DataFrame(rules, columns=["Rule", "How it was applied"])
