"""Every setting a client's JSON file may contain, with a one-line explanation.

This is the single list the documentation is made from (docs/SETTINGS.md, run
python -m cleaner.settings.schema > docs/SETTINGS.md) and a test checks that every
setting the program reads is listed here, so the documentation cannot fall behind.
"""

# Settings of one column, under "columns": {"<column name>": {...}}
COLUMN_KEYS = {
    "type": ("text, number, whole_number, email, date", "What the column holds. Default text."),
    "required_column": ("true / false", "false: it is fine if the file has no such column."),
    "aliases": ("list of names", 'Other headers for the same column, e.g. ["qty"].'),
    "missing": ("reject / review / flag / ignore", "What to do with an empty cell."),
    "invalid": ("reject / review / flag / ignore", "What to do with a wrong value (bad email, not a number, not a date, not in allowed list)."),
    "duplicate": ("reject / review / flag / ignore", "What to do when a value repeats. review marks ALL rows that share it, the others mark the later ones."),
    "negative": ("reject / review / flag / ignore", "What to do with a number below 0."),
    "negative_note": ("text", "The reason written for a negative number."),
    "case": ("keep / title / lower / upper", "Capital letters: Rahim Ahmed / rahim ahmed / RAHIM AHMED."),
    "compare": ("ignore_case / exact / digits_only", "When two values count as the same (for duplicates)."),
    "phone": ("true / \"bd\"", 'true: remove spaces, dashes, dots, brackets. "bd": Bangladeshi mobile, +88 / 88 / missing 0 / .0 / Bangla digits become 01XXXXXXXXX; anything else is invalid.'),
    "replace": ("{\"wrong\": \"right\"}", "Exact replacements. Capital letters do not matter on the left."),
    "allowed": ("list", "Any other value counts as invalid."),
    "canonical": ("list or \"auto\"", "A misspelling is changed to the closest correct value, only when exactly one is clearly closest. auto learns the correct values from the values that appear often."),
    "null_words": ("list", "Words that mean empty in this column (replaces the file-level list for this column)."),
    "default": ("text or number", "Written into empty cells and cells holding a null word, and logged."),
    "standardise": ("true / false", "Dates: write as YYYY-MM-DD. Day comes before month."),
    "date_formats": ("list of formats", 'With standardise: accept ONLY these, e.g. ["%d/%m/%Y", "%m-%d-%Y"], plus YYYY-MM-DD.'),
    "format": ("date format", "Dates: the one format the dates must have; used only to check them."),
    "strip_time": ("true / false", "Dates: 2024-07-13 14:08:02 counts as 2024-07-13."),
    "keep_time": ("true / false", "Dates: keep the time of day (YYYY-MM-DD HH:MM:SS); 12-hour AM/PM is understood. Not together with strip_time."),
    "excel_dates": ("true / false", "Dates: Excel serial numbers such as 45672 become dates. Needs standardise."),
    "units": ("list", 'Numbers: "25 pcs" is read as 25, e.g. ["pc", "pcs", "nos"].'),
    "positive": ("true / false", "Numbers: must be above 0."),
    "min": ("number", "Numbers: smallest allowed value."),
    "max": ("number", "Numbers: biggest allowed value."),
    "bangla_digits": ("true / false", "Read Bangla digits as 0-9. On by default for number, date, phone and id columns."),
    "words": ("true / false", 'Numbers: "two" and "twenty five" are read as numbers.'),
    "integer_if_whole": ("true / false", "Numbers: 1500.0 is written 1500."),
    "percent_of": ("{\"columns\": [...], \"fractions\": true, \"round_to\": 0}", 'Numbers: "10%", "10 percent" or 0.1 becomes the amount (that percent of the product of the listed columns).'),
    "id_format": ("{\"prefix\": \"ORD-\", \"digits\": 6}", '"ord 123" and "101116" become ORD-000123 and ORD-101116.'),
    "pattern": ("regular expression", "The whole value must match, otherwise it is invalid."),
    "email_domains": ("list", 'Emails: "gmial.com" becomes "gmail.com" when exactly one listed domain is close.'),
}

# Settings of the whole file, next to "columns"
FILE_KEYS = {
    "columns": ("object", "One entry per column, see the column settings."),
    "null_words": ("list", 'Words that mean empty, e.g. ["n/a", "none", "-"]. Default list also holds Excel errors such as #N/A and #REF!.'),
    "duplicate_groups": ("list", 'Rows that repeat as a group: [{"columns": ["email", "phone"], "action": "flag"}]. Default action: flag.'),
    "summary": ("sales / orders", '"sales" adds revenue figures, "orders" adds the orders report (needs "orders").'),
    "inventory": ("object", "Turns on the stock report, see the inventory settings."),
    "reference": ("object", "A reference list such as a price list, see the reference settings."),
    "checks": ("list", "Row rules, see the row rule types."),
    "orders": ("object", "Settings of the orders report (summary: orders)."),
    "file_prefix": ("text", "Start of the report file names. Default: the client name."),
}

INVENTORY_KEYS = {
    "sku": ("column", "Product ID column (needed)."),
    "name": ("column", "Product name column."),
    "category": ("column", "Category column."),
    "quantity": ("column", "Quantity column (needed)."),
    "price": ("column", "Unit price column."),
    "reorder": ("column", "Reorder level column."),
    "date": ("column", "Date column (needed with rows_are: counts)."),
    "direction": ("column", "Column saying whether a row is stock in or out."),
    "group_by": ("list of columns", "Report one stock line per SKU and these columns (e.g. warehouse)."),
    "rows_are": ("entries / counts / movements", "What each row means."),
    "negative": ("exclude / subtract", "How a negative quantity is used."),
    "valuation": ("weighted / latest / none", "How stock value is worked out."),
    "missing_price": ("not_valued / average / exclude", "What to do when a price is missing."),
    "reorder_rule": ("latest / highest / fixed", "Which reorder level to use."),
    "fixed_level": ("number", "The level, with reorder_rule fixed."),
    "low_when": ("below / at_or_below", "When stock counts as low."),
    "duplicate_entries": ("count_all / count_once", "Repeated entries."),
    "outlier_action": ("review / flag", "What to do with an unusually large or small quantity."),
    "outlier_ratio": ("number above 1", "How many times the usual size counts as unusual. Default 5."),
    "sku_name_check": ("review / flag / ignore", "Check that one SKU has one product name."),
    "standardise_names": ("true / false", "Each SKU's product name is written in its most common spelling."),
    "fill_sku": ("true / false", "Fill a missing SKU from the product name."),
    "fill_sku_majority": ("true / false", "With fill_sku: when one name appears under several SKUs, the most common SKU is used."),
    "in_words": ("list", "Words in the direction column that mean stock in."),
    "out_words": ("list", "Words in the direction column that mean stock out."),
    "count_review": ("true / false", "Rows waiting in the review file still count in the stock. Default true; false: not counted until reviewed."),
    "note": ("text", "A free note printed with the stock report rules."),
}

REFERENCE_KEYS = {
    "file": ("path", "The reference file (csv or xlsx). Looked for next to the working folder, in clients/, then in the project folder."),
    "sheet": ("text", "Excel sheet name."),
    "key": ("column", "Your column that holds the code (for example product_sku). Must be listed under columns."),
    "key_column": ("text", "The code column in the reference file, if its name differs from key."),
    "columns": ("{\"your column\": \"reference column\"}", "Which of your columns are listed in the reference."),
    "fill_key_from": ("column", "A missing code is filled from this column (e.g. product_name) when exactly one reference row fits."),
    "fill_missing": ("true / false", "Empty cells are filled from the reference. Default true."),
    "canonical": ("true / false", "Names and categories in the reference are the correct spellings. Default true."),
    "check": ("{\"column\": \"review\"}", "A value that differs from the reference goes to review / flag / reject."),
    "tolerance": ("number", "Numbers may differ by this much before they count as different. Default 0.5."),
    "unknown_key": ("reject / review / flag / ignore", "A code that is not in the reference. Default review."),
}

ORDERS_KEYS = {
    "status": ("column", "Order status (needed)."),
    "quantity": ("column", "Quantity (needed)."),
    "price": ("column", "Unit price (needed)."),
    "discount": ("column", "Discount amount."),
    "line_total": ("column", "Line total."),
    "order_id": ("column", "Order number, to count orders instead of lines."),
    "date": ("column", "Order date, for sales by month."),
    "channel": ("column", "Sales channel."),
    "category": ("column", "Product category."),
    "city": ("column", "City."),
    "product": ("column", "Product name."),
    "customer": ("column", "Customer identifier (phone, email), for repeat-customer rate."),
    "coupon": ("column", "Coupon code."),
    "sold_when": ("list", 'Status words that count as a sale. Default ["Delivered"].'),
    "returned": ("list", 'Status words for a return. Default ["Returned"].'),
    "cancelled": ("list", 'Status words for a cancellation. Default ["Cancelled"].'),
    "top": ("number", "How many rows in the top lists. Default 10."),
}

# Row rules under "checks": every rule has "type", an optional "action" (default review) and "reason".
CHECK_KEYS = {
    "calc": ("target, formula or formulas, tolerance", "The target column (tolerance default 0.01) must equal the formula of other columns, e.g. quantity * unit_price - discount + shipping_fee. With several formulas any one may match."),
    "date_order": ("first, then", "The first date may not be after the second (ordered, then delivered)."),
    "date_range": ("column, min and/or max", 'A date must lie inside the range. Dates like 2025-01-01 or "today".'),
    "conditional": ("if, then", 'If the "if" columns have these values then the "then" columns must be "filled", "empty", in a list, or {"not_contains": [...]} / {"contains_any": [...]}.'),
    "group_same": ("key, columns, all_rows", "Rows that share the key must agree on the columns. Default: the minority rows are marked; all_rows true marks every row of a disagreeing group."),
    "match": ("any or all, action", "Rows whose columns match the listed words (exact, or starts_with / contains / ends_with), for example test orders."),
}

SECTIONS = [
    ("Settings of one column", "under columns", COLUMN_KEYS),
    ("Settings of the whole file", "next to columns", FILE_KEYS),
    ("Inventory report", '"inventory": {...}', INVENTORY_KEYS),
    ("Reference list", '"reference": {...}', REFERENCE_KEYS),
    ("Orders report", '"orders": {...} with "summary": "orders"', ORDERS_KEYS),
    ("Row rules", '"checks": [...], one entry per rule, by "type"', CHECK_KEYS),
]


def settings_reference():
    """The whole documentation as Markdown."""
    out = ["# Settings reference", "",
           "Generated from `src/cleaner/settings/schema.py`. Do not edit this file by hand: change the schema and run",
           "`python -m cleaner.settings.schema > docs/SETTINGS.md`.", "",
           "A client's settings live in `clients/<name>.json`. Examples: `samples/projects/*/settings.json`.", ""]
    for title, where, table in SECTIONS:
        out += [f"## {title}", f"Where: {where}", "", "| Setting | Values | What it does |", "|---|---|---|"]
        for key, (values, text) in table.items():
            out.append(f"| `{key}` | {values.replace('|', '/')} | {text.replace('|', '/')} |")
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    print(settings_reference())
