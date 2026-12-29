"""Checks a settings file and stops with a clear message on a typo."""

import re

from cleaner.checks.row_rules import CHECK_TYPES, parse_formula
from cleaner.constants import ACTIONS, CASES, COMPARE, NUMBER_TYPES, TYPES
from cleaner.errors import CleanerError


def check_settings(settings):
    """Catch typos such as "rejct" before any cleaning starts."""
    columns = settings.get("columns")
    if not isinstance(columns, dict) or not columns:
        raise CleanerError('The settings need a "columns" section with at least one column.')
    for column, spec in columns.items():
        if spec.get("type", "text") not in TYPES:
            raise CleanerError(f"Column '{column}': type must be one of {TYPES}")
        if spec.get("compare", "ignore_case") not in COMPARE:
            raise CleanerError(f"Column '{column}': compare must be one of {COMPARE}")
        if spec.get("case", "keep") not in CASES:
            raise CleanerError(f"Column '{column}': case must be one of {CASES}")
        if spec.get("merge_wins", "off") not in ("yes", "no", "off"):
            raise CleanerError(f'Column \'{column}\': merge_wins must be "yes", "no" or "off".')
        canon = spec.get("canonical")
        if canon is not None and canon != "auto" and not (
                isinstance(canon, list) and canon and all(isinstance(c, str) and c.strip() for c in canon)):
            raise CleanerError(f'Column \'{column}\': canonical must be "auto" or a list of words.')
        units = spec.get("units")
        if units is not None and not (isinstance(units, list) and all(isinstance(u, str) and u.strip() for u in units)):
            raise CleanerError(f"Column '{column}': units must be a list of words, e.g. [\"pcs\", \"nos\"].")
        check_international_column_settings(column, spec, columns)
        for problem in ("missing", "invalid", "duplicate", "negative", "role_email", "disposable_email"):
            if spec.get(problem, "ignore") not in ACTIONS:
                raise CleanerError(f"Column '{column}': {problem} must be one of {ACTIONS}")
        check_order_column_settings(column, spec, columns)
    for group in settings.get("duplicate_groups", []):
        if group.get("action", "flag") not in ACTIONS + ["merge"]:
            raise CleanerError(f"duplicate_groups: action must be one of {ACTIONS + ['merge']}")
        if group.get("survivor", "most_complete") not in ("most_complete", "first", "last"):
            raise CleanerError('duplicate_groups: survivor must be "most_complete", "first" or "last".')
        if group.get("on_conflict", "review") not in ("review", "keep"):
            raise CleanerError('duplicate_groups: on_conflict must be "review" or "keep".')
        similar = group.get("similar")
        if similar is not None and (isinstance(similar, bool) or not isinstance(similar, (int, float))
                                    or not 0.5 <= similar <= 1):
            raise CleanerError('duplicate_groups: "similar" must be a number from 0.5 to 1, e.g. 0.9.')
        for key in ("same", "same_any", "ignore_words", "ignore_columns"):
            if key in group and not (isinstance(group[key], list) and all(isinstance(v, str) for v in group[key])):
                raise CleanerError(f'duplicate_groups: "{key}" must be a list.')
        if ("same" in group or "same_any" in group or "ignore_words" in group) and not similar:
            raise CleanerError('duplicate_groups: "same", "same_any" and "ignore_words" are used together with "similar".')
        unknown = [c for c in group["columns"] + group.get("same", []) + group.get("same_any", []) if c not in columns]
        if unknown:
            raise CleanerError(f'duplicate_groups uses {unknown}, which is not listed under "columns".')
    if settings.get("summary") not in (None, "sales", "orders"):
        raise CleanerError('summary must be "sales", "orders" or left out.')
    for key in ("unicode_cleanup", "excel_report"):
        if key in settings and not isinstance(settings[key], bool):
            raise CleanerError(f"{key} must be true or false.")
    check_read_settings(settings.get("read"))
    check_derive_settings(settings)
    check_order_settings(settings)
    check_orders_report_settings(settings)
    check_inventory_settings(settings)


def check_international_column_settings(column, spec, columns):
    from cleaner.rules.geo import to_iso2
    where = f"Column '{column}'"
    if spec.get("phone_format", "e164") not in ("e164", "international"):
        raise CleanerError(f'{where}: phone_format must be "e164" or "international".')
    if "default_country" in spec and not to_iso2(str(spec["default_country"])):
        raise CleanerError(f'{where}: default_country "{spec["default_country"]}" is not a country. Use a name or a code such as "US".')
    if "country_column" in spec and spec["country_column"] not in columns:
        raise CleanerError(f'{where}: country_column "{spec["country_column"]}" is not listed under "columns".')
    choices = {"country": ("iso2", "iso3", "name"), "state": ("abbr", "name"), "url": ("domain", "clean", "https", "linkedin")}
    for key, allowed in choices.items():
        if key in spec and spec[key] not in allowed:
            raise CleanerError(f"{where}: {key} must be one of {list(allowed)}.")
    for key in ("company", "company_group", "email_typos", "postal_code", "strip_titles", "drop_the"):
        if key in spec and not isinstance(spec[key], bool):
            raise CleanerError(f"{where}: {key} must be true or false.")
    if "keep_caps" in spec and not (isinstance(spec["keep_caps"], list) and all(isinstance(w, str) for w in spec["keep_caps"])):
        raise CleanerError(f"{where}: keep_caps must be a list of words, e.g. [\"BMW\", \"IBM\"].")
    if spec.get("postal_code") and not (spec.get("country_column") or spec.get("default_country")):
        raise CleanerError(f"{where}: postal_code needs country_column or default_country, because postal codes differ by country.")
    for key in ("role_email", "disposable_email", "email_typos"):
        if key in spec and spec.get("type") != "email":
            raise CleanerError(f'{where}: {key} needs "type": "email".')


def check_read_settings(options):
    if options is None:
        return
    if not isinstance(options, dict):
        raise CleanerError('"read" must be an object such as {"header_row": "auto"}.')
    header = options.get("header_row", 1)
    if header != "auto" and not (isinstance(header, int) and not isinstance(header, bool) and header >= 1):
        raise CleanerError('read: header_row must be "auto" or a row number (1 or more).')
    rows = options.get("header_rows", 1)
    if isinstance(rows, bool) or not isinstance(rows, int) or not 1 <= rows <= 4:
        raise CleanerError("read: header_rows must be a number from 1 to 4.")
    delimiter = options.get("delimiter", "auto")
    if delimiter not in ("auto", "comma", "semicolon", "tab", "pipe", ",", ";", "\t", "|"):
        raise CleanerError('read: delimiter must be auto, comma, semicolon, tab or pipe.')
    for key in ("fill_merged", "drop_total_rows", "fix_mojibake"):
        if key in options and not isinstance(options[key], bool):
            raise CleanerError(f"read: {key} must be true or false.")
    for key in ("encoding", "sheet"):
        if key in options and not isinstance(options[key], str):
            raise CleanerError(f"read: {key} must be text.")


DERIVE_FIELDS = {
    "split": ["type", "column", "from", "separator", "part"],
    "extract": ["type", "column", "from", "pattern", "group"],
    "concat": ["type", "column", "from", "separator"],
    "bd_location": ["type", "from", "district", "division"],
    "date_parts": ["type", "from", "parts"],
}


def check_derive_settings(settings):
    rules = settings.get("derive")
    if rules is None:
        return
    if not isinstance(rules, list):
        raise CleanerError('"derive" must be a list of rules.')
    columns = settings["columns"]
    made = []
    for number, rule in enumerate(rules, 1):
        where = f"derive, rule {number}"
        if not isinstance(rule, dict) or rule.get("type") not in DERIVE_FIELDS:
            raise CleanerError(f"{where}: type must be one of {list(DERIVE_FIELDS)}")
        kind = rule["type"]
        extra = sorted(set(rule) - set(DERIVE_FIELDS[kind]))
        if extra:
            raise CleanerError(f"{where}: {extra} is not a setting of {kind}. Allowed: {DERIVE_FIELDS[kind]}")
        if "from" not in rule or (kind != "bd_location" and kind != "date_parts" and "column" not in rule):
            raise CleanerError(f'{where}: "from" and "column" are needed.')
        sources = rule["from"] if kind == "concat" else [rule["from"]]
        if kind == "concat" and not (isinstance(rule["from"], list) and rule["from"]):
            raise CleanerError(f'{where}: "from" must be a list of columns.')
        for source in sources:
            if source not in columns and source not in made:
                raise CleanerError(f'{where}: "{source}" is not listed under "columns" (or made by an earlier rule).')
        if kind == "extract":
            try:
                re.compile(rule.get("pattern", ""))
            except re.error as error:
                raise CleanerError(f"{where}: pattern is not a valid regular expression ({error}).")
            if "pattern" not in rule:
                raise CleanerError(f'{where}: "pattern" is needed.')
        if kind == "date_parts":
            from cleaner.rules.derive import DATE_PARTS
            parts = rule.get("parts")
            if not (isinstance(parts, list) and parts and all(p in DATE_PARTS for p in parts)):
                raise CleanerError(f"{where}: parts must be a list of {DATE_PARTS}.")
        for key in ("part", "group"):
            if key in rule and (isinstance(rule[key], bool) or not isinstance(rule[key], int)):
                raise CleanerError(f"{where}: {key} must be a whole number.")
        from cleaner.rules.derive import derived_names
        made += derived_names([rule])


def settings_warnings(settings):
    """Unknown setting names are not an error (older files may have them) but are almost always a typo."""
    from difflib import get_close_matches

    from cleaner.settings import schema
    out = []

    def look(where, found, allowed):
        for key in found:
            if key in allowed or str(key).startswith("_"):
                continue
            near = get_close_matches(key, allowed, n=1, cutoff=0.6)
            out.append(f'{where}: unknown setting "{key}" was ignored.' + (f' Did you mean "{near[0]}"?' if near else ""))

    look("settings", settings, schema.FILE_KEYS)
    for column, spec in (settings.get("columns") or {}).items():
        look(f"column '{column}'", spec, schema.COLUMN_KEYS)
    for name, table in (("inventory", schema.INVENTORY_KEYS), ("reference", schema.REFERENCE_KEYS),
                        ("orders", schema.ORDERS_KEYS), ("read", schema.READ_KEYS)):
        if isinstance(settings.get(name), dict):
            look(name, settings[name], table)
    for group in settings.get("duplicate_groups") or []:
        look("duplicate_groups", group, schema.DUPLICATE_KEYS)
    return out


INV_CHOICES = {
    "rows_are": ["entries", "counts", "movements"],
    "negative": ["exclude", "subtract"],
    "valuation": ["weighted", "latest", "none"],
    "missing_price": ["not_valued", "average", "exclude"],
    "reorder_rule": ["latest", "highest", "fixed"],
    "low_when": ["below", "at_or_below"],
    "duplicate_entries": ["count_all", "count_once"],
    "outlier_action": ["review", "flag"],
}


INV_COLUMN_KEYS = ["sku", "name", "category", "quantity", "price", "reorder", "date", "direction"]


def check_inventory_settings(settings, columns_in_file=None):
    inv = settings.get("inventory")
    if inv is None:
        return
    for key, allowed in INV_CHOICES.items():
        if inv.get(key, allowed[0]) not in allowed:
            raise CleanerError(f'inventory: "{key}" must be one of {allowed}')
    if inv.get("sku_name_check", "ignore") not in ACTIONS or inv.get("sku_name_check") == "reject":
        raise CleanerError('inventory: "sku_name_check" must be review, flag or ignore')
    ratio = inv.get("outlier_ratio")
    if ratio is not None and (isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or ratio <= 1):
        raise CleanerError('inventory: "outlier_ratio" must be a number bigger than 1, e.g. 5')
    if not inv.get("sku") or not inv.get("quantity"):
        raise CleanerError("The inventory report needs a product ID (SKU) column and a quantity column.")
    if inv.get("rows_are") == "counts" and not inv.get("date"):
        raise CleanerError("To use the latest stock count, choose which column has the date.")
    if inv.get("reorder_rule") == "fixed" and inv.get("fixed_level") is None:
        raise CleanerError("Enter the fixed reorder level for the inventory report.")
    if columns_in_file is not None:
        used = [inv[k] for k in INV_COLUMN_KEYS if inv.get(k)] + list(inv.get("group_by", []))
        absent = sorted(set(used) - set(columns_in_file))
        if absent:
            raise CleanerError(f"The inventory report uses columns that are not in this file: {absent}\n"
                               f"Columns in the file: {list(columns_in_file)}")


def check_order_column_settings(column, spec, columns):
    where = f"Column '{column}'"
    if spec.get("phone") not in (None, False, True, "bd", "intl"):
        raise CleanerError(f'{where}: phone must be true, false, "bd" or "intl".')
    fmt = spec.get("id_format")
    if fmt is not None and not (isinstance(fmt, dict) and isinstance(fmt.get("prefix"), str)
                                and isinstance(fmt.get("digits"), int) and not isinstance(fmt["digits"], bool)
                                and fmt["digits"] >= 1):
        raise CleanerError(f'{where}: id_format must look like {{"prefix": "ORD-", "digits": 6}}.')
    if spec.get("pattern") is not None:
        try:
            re.compile(spec["pattern"])
        except (re.error, TypeError) as error:
            raise CleanerError(f"{where}: pattern is not a valid regular expression ({error}).")
    if "default" in spec and not isinstance(spec["default"], (str, int, float)):
        raise CleanerError(f"{where}: default must be a text or a number.")
    words = spec.get("null_words")
    if words is not None and not (isinstance(words, list) and all(isinstance(w, str) for w in words)):
        raise CleanerError(f"{where}: null_words must be a list of words.")
    for key in ("bangla_digits", "words", "integer_if_whole", "keep_time", "excel_dates"):
        if key in spec and not isinstance(spec[key], bool):
            raise CleanerError(f"{where}: {key} must be true or false.")
    if spec.get("keep_time") and spec.get("strip_time"):
        raise CleanerError(f"{where}: use either keep_time or strip_time, not both.")
    if "date_order" in spec:
        if spec["date_order"] not in ("dmy", "mdy", "auto"):
            raise CleanerError(f'{where}: date_order must be "dmy", "mdy" or "auto".')
        if not (spec.get("type") == "date" and spec.get("standardise")):
            raise CleanerError(f'{where}: date_order needs "type": "date" and "standardise": true.')
    if (spec.get("keep_time") or spec.get("excel_dates")) and not (spec.get("type") == "date" and spec.get("standardise")):
        raise CleanerError(f'{where}: keep_time and excel_dates need "type": "date" and "standardise": true.')
    rule = spec.get("percent_of")
    if rule is not None:
        if not (isinstance(rule, dict) and isinstance(rule.get("columns"), list) and rule["columns"]):
            raise CleanerError(f'{where}: percent_of must look like {{"columns": ["quantity", "unit_price"]}}.')
        unknown = [c for c in rule["columns"] if c not in columns]
        if unknown:
            raise CleanerError(f'{where}: percent_of uses {unknown}, which is not listed under "columns".')
        if not isinstance(rule.get("round_to", 0), int) or not 0 <= rule.get("round_to", 0) <= 6:
            raise CleanerError(f"{where}: round_to must be a whole number from 0 to 6.")
        if spec.get("type") not in NUMBER_TYPES:
            raise CleanerError(f"{where}: percent_of needs a number type.")
    domains = spec.get("email_domains")
    if domains is not None and not (isinstance(domains, list) and domains and all(isinstance(d, str) and d.strip() for d in domains)):
        raise CleanerError(f"{where}: email_domains must be a list such as [\"gmail.com\"].")


def check_order_settings(settings):
    columns = settings["columns"]
    ref = settings.get("reference")
    if ref is not None:
        if not (isinstance(ref, dict) and isinstance(ref.get("file"), str) and ref.get("key") in columns
                and isinstance(ref.get("columns"), dict) and ref["columns"]):
            raise CleanerError('"reference" needs a "file", a "key" (a column listed under "columns") and "columns" '
                               '(your column -> the column in the reference file).')
        unknown = [c for c in ref["columns"] if c not in columns]
        if unknown:
            raise CleanerError(f'reference: {unknown} are not listed under "columns".')
        for name in ("check",):
            for column, action in (ref.get(name) or {}).items():
                if column not in ref["columns"] or action not in ACTIONS:
                    raise CleanerError(f'reference check: "{column}": "{action}" - use a column from reference "columns" '
                                       f"and an action from {ACTIONS}.")
        if ref.get("unknown_key", "review") not in ACTIONS:
            raise CleanerError(f"reference: unknown_key must be one of {ACTIONS}")
        if ref.get("fill_key_from") is not None and ref["fill_key_from"] not in ref["columns"]:
            raise CleanerError("reference: fill_key_from must be one of the reference \"columns\".")
    rules = settings.get("checks", [])
    if not isinstance(rules, list):
        raise CleanerError('"checks" must be a list of rules.')
    for number, rule in enumerate(rules, 1):
        where = f"checks, rule {number}"
        if not isinstance(rule, dict) or rule.get("type") not in CHECK_TYPES:
            raise CleanerError(f"{where}: type must be one of {CHECK_TYPES}")
        if rule.get("action", "review") not in ACTIONS:
            raise CleanerError(f"{where}: action must be one of {ACTIONS}")

        def need(*names):
            for name in names:
                if name not in rule:
                    raise CleanerError(f'{where}: "{name}" is missing.')

        def known(*names):
            unknown = [n for n in names if n not in columns]
            if unknown:
                raise CleanerError(f'{where}: {unknown} is not listed under "columns".')

        kind = rule["type"]
        if kind == "calc":
            need("target")
            formulas = rule.get("formulas") or ([rule["formula"]] if "formula" in rule else [])
            if not formulas:
                raise CleanerError(f'{where}: give a "formula" (or a list of "formulas").')
            known(rule["target"])
            for text in formulas:
                known(*parse_formula(text, where)[1])
        elif kind == "date_order":
            need("first", "then")
            known(rule["first"], rule["then"])
        elif kind == "date_range":
            need("column")
            known(rule["column"])
            if "min" not in rule and "max" not in rule:
                raise CleanerError(f'{where}: give "min" and/or "max" (a date like 2025-01-01, or "today").')
        elif kind == "conditional":
            need("if", "then")
            if not isinstance(rule["if"], dict) or not isinstance(rule["then"], dict) or not rule["if"] or not rule["then"]:
                raise CleanerError(f'{where}: "if" and "then" must each list at least one column.')
            known(*rule["if"], *rule["then"])
        elif kind == "group_same":
            need("key", "columns")
            known(rule["key"], *rule["columns"])
        elif kind == "match":
            if not isinstance(rule.get("any") or rule.get("all"), dict):
                raise CleanerError(f'{where}: give "any" or "all" with columns and the values to look for.')
            known(*(rule.get("any") or rule.get("all")))


#   "summary": "orders",
#   "orders": {"status": "order_status", "quantity": "quantity", "price": "unit_price",        (these three are needed)
#              "discount": "discount", "line_total": "line_total", "order_id": "order_id", "date": "order_date",
#              "channel": "channel", "category": "category", "city": "city", "product": "product_name",
#              "customer": "phone", "coupon": "coupon_code",                                 (all optional)
#              "sold_when": ["Delivered"], "returned": ["Returned"], "cancelled": ["Cancelled"], "top": 10}
ORDER_COLUMN_KEYS = ["status", "quantity", "price", "discount", "line_total", "order_id", "date", "channel",
                     "category", "city", "product", "customer", "coupon"]


def check_orders_report_settings(settings):
    if settings.get("summary") != "orders":
        return
    cfg = settings.get("orders")
    if not isinstance(cfg, dict):
        raise CleanerError('summary "orders" needs an "orders" section.')
    for needed in ("status", "quantity", "price"):
        if needed not in cfg:
            raise CleanerError(f'"orders" needs "{needed}": the name of that column.')
    for key in ORDER_COLUMN_KEYS:
        if key in cfg and cfg[key] not in settings["columns"]:
            raise CleanerError(f'"orders": {key} is "{cfg[key]}", which is not listed under "columns".')
    for key in ("sold_when", "returned", "cancelled"):
        if key in cfg and not (isinstance(cfg[key], list) and all(isinstance(v, str) for v in cfg[key])):
            raise CleanerError(f'"orders": {key} must be a list of status words.')
