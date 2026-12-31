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
    "case": ("keep / title / name / job_title / lower / upper", "Capital letters: Rahim Ahmed / rahim ahmed / RAHIM AHMED. name: for people from anywhere (O'Neil, McDonald, van der Berg, de la Cruz); a name that already mixes capital and small letters is left as it is, and scripts without capitals are never changed. job_title: HEAD OF IT becomes Head of IT, vp of sales becomes VP of Sales (CEO, CFO, HR, IT, VP ... stay in capitals)."),
    "compare": ("ignore_case / exact / digits_only", "When two values count as the same (for duplicates)."),
    "phone": ("true / \"bd\" / \"intl\"", 'true: remove spaces, dashes, dots, brackets. "bd": Bangladeshi mobile, +88 / 88 / missing 0 / .0 / Bangla digits become 01XXXXXXXXX; anything else is invalid. "intl": a phone number from any country is written in the international form +14155552671 (extension: +14155552671;ext=12); numbers without a country code use default_country or country_column; numbers that are not valid for their country are invalid.'),
    "phone_format": ("e164 / international", 'With phone "intl": +14155552671 (default) or +1 415-555-2671.'),
    "default_country": ("country name or code", 'The country to assume for phone numbers, states and postal codes when the row does not say, e.g. "US" or "United Kingdom".'),
    "country_column": ("column name", "The column that holds the country of the row. Phone numbers, states and postal codes are read and checked for that country."),
    "country": ("iso2 / iso3 / name", 'The country is written one way: "usa", "U.S.", "United States" become US (iso2), USA (iso3) or United States (name). Unknown countries are invalid.'),
    "state": ("abbr / name", 'US states, Canadian provinces and Australian states: "california" becomes CA (abbr) or CA becomes California (name).'),
    "postal_code": ("true / false", "Postal codes are written the usual way for the country (sw1a1aa becomes SW1A 1AA, a lost leading zero comes back: 2134 becomes 02134) and checked. Needs country_column or default_country. About 45 countries."),
    "strip_titles": ("true / false", "Names: a title at the start (Mr, Mrs, Ms, Dr, Prof, Herr, Frau ...) is removed: Ms. Bryan becomes Bryan."),
    "company": ("true / false", 'Company names: Ltd / Limited / LTD., Inc. / Incorporated, GmbH, S.A. and about 30 other endings are written one way; ACME INDUSTRIES becomes Acme Industries. Names that mix capital and small letters keep their capitals. Dotted initials (J.C.) and two-letter words in ALL CAPS names (AR) stay in capitals. Only a comma directly before a legal ending is removed.'),
    "drop_the": ("true / false", 'With company: a leading "The" is removed (The Hilltop Construction becomes Hilltop Construction). Off by default: it would also change The Home Depot.'),
    "keep_caps": ("list", 'With company: words that stay in capitals, e.g. ["BMW", "SKF"]. Short words without vowels (HP, SKF) are kept automatically.'),
    "company_group": ("true / false", "Every row of the same company (Acme Inc / ACME Incorporated / The Acme, Inc.) gets the most common spelling. Never adds a legal ending or a word, and never removes a comma between names."),
    "url": ("domain / clean / https / linkedin", 'Web addresses: domain = example.com; clean = https://example.com/path (no www, no tracking parameters like utm_source, no #fragment; http stays http); https = like clean, and http:// becomes https://; linkedin = https://www.linkedin.com/in/name. Anything that is not a web address is invalid.'),
    "email_typos": ("true / false", "Emails (type email): gmial.com, hotmial.com, yaho.com ... of the well-known providers are corrected. A domain that is used 3 times or more and at least a fifth as often as the correct one is left alone."),
    "role_email": ("reject / review / flag / ignore", "Emails (type email): what to do with shared mailboxes such as info@, sales@, support@, noreply@."),
    "disposable_email": ("reject / review / flag / ignore", "Emails (type email): what to do with throw-away domains such as mailinator.com or yopmail.com."),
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
    "date_order": ("dmy / mdy / auto", "Dates: which comes first in 03/04/2025. dmy = day first (default), mdy = month first, auto = decided from the column (a 25 can only be a day). Needs standardise."),
    "email_domains": ("list", 'Emails: "gmial.com" becomes "gmail.com" when exactly one listed domain is close.'),
    "merge_wins": ("yes / no / off", 'With merge: keep a winning value when merging duplicates. "yes" (block flag): yes, y, true, 1, x, unsubscribed, opted out, do not contact or bounced wins; "no" (consent flag): no, n, false, 0, unsubscribed or opted out wins; "off": normal merge. The same words in French, Spanish, German, Portuguese, Italian, Dutch and Bangla count too (the list is in consent_terms.py and is not complete). A negated or withdrawn consent name (such as \"no consent\") picks no winner: rows that differ go to review. Defaults are guessed from the column name and aliases; set merge_wins when the guess is wrong or missing.'),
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
    "read": ("object", "How to read the file, see the read settings."),
    "unicode_cleanup": ("true / false", "Remove hidden characters, turn smart quotes / long dashes / full-width letters and odd spaces into plain ones, in every cell."),
    "excel_report": ("true / false", "false: write only the CSV files, no Excel report (much faster for files with hundreds of thousands of rows). Default true."),
    "derive": ("list", "New columns made from existing ones, see the derive types."),
    "file_prefix": ("text", "Start of the report file names. Default: the client name."),
}

READ_KEYS = {
    "sheet": ("text / all", "Excel sheet (or database table) to read. all: every sheet, stacked, with columns _sheet and _sheet_row."),
    "header_row": ("auto / number", "auto: skip title lines above the table and find the column names. A number: the row of the file that holds them. Default: the first row."),
    "header_rows": ("1-4", "The column names are written over this many rows (a group above a name); they are joined, e.g. \"Sales Jan\"."),
    "delimiter": ("auto / comma / semicolon / tab / pipe", "What separates the columns of a text file. Default auto."),
    "encoding": ("auto / name", "The text encoding. Default auto (UTF-8, UTF-16, Windows-1252 are recognised)."),
    "fill_merged": ("true / false", "Excel merged cells: the value is copied into every cell it covers. Default true."),
    "drop_total_rows": ("true / false", "Rows such as Total or Grand total are removed (and listed in the notes)."),
    "fix_mojibake": ("true / false", "Repair text that was saved in the wrong encoding (Ã© instead of é, à¦¬ instead of ব)."),
}

DERIVE_KEYS = {
    "split": ("column, from, separator, part", "Part number part (1 = first, -1 = last) of the text in from, cut at separator (default a space)."),
    "extract": ("column, from, pattern, group", "The text that matches the regular expression pattern (group number group, default 0)."),
    "concat": ("column, from (list), separator", "The listed columns written one after another, empty ones skipped."),
    "bd_location": ("from, district, division", "Finds the Bangladesh district and division named in an address text. Creates the columns named in district and division (default district, division). If an address names several places, the last one wins."),
    "date_parts": ("from, parts", "Needs a column already written as YYYY-MM-DD. parts: any of year, month, month_name, day, weekday, quarter, week. Creates <from>_<part> columns."),
}

DUPLICATE_KEYS = {
    "columns": ("list", "The columns that make two rows the same."),
    "action": ("reject / review / flag / ignore / merge", "What to do with the repeated rows. Default flag. merge: the rows of one person are folded into one record: the most complete row stays, its empty cells are filled from the others, the others go to the rejected file as \"Merged into row N\", and the column _merged_from lists them. Rows with different non-empty emails are never merged, also not through a chain of matches: they all go to review. Weak matches (phone/company only), shared mailboxes (info@, sales@ ...), and similar-but-not-identical names without a shared non-shared email go to review instead of merging. A rule that matches only person or company names (no same_any) merges only identical rows; rows that differ in any column go to review."),
    "survivor": ("most_complete / first / last", "With merge: which row stays. Default most_complete."),
    "ignore_columns": ("list", "With merge: columns whose values may differ without it counting as a conflict (identifier columns such as id or customer_id are always ignored)."),
    "on_conflict": ("review / keep", "With merge: review (default) sends a record whose merged rows disagree to the review file; keep does not."),
    "similar": ("0.5 - 1", "Fuzzy matching: texts that are at least this similar (0.9 = very close) count as the same, after capitals, punctuation, titles such as Md. / Mr and company endings such as Ltd are ignored. Names alone are risky (Ali / Alim count as similar): add same_any or same. Measured on 5,000 customers with an answer key: name + same phone or email found 91% of the repeats with no false alarms; name + same city alone had only 16% correct alarms."),
    "same": ("list", "With similar: these columns must be exactly the same (for example city or birth date) before two rows are compared."),
    "same_any": ("list", "With similar: two rows are only compared when they share at least one of these (for example [\"phone\", \"email\"]). Best precision: the same person re-registers with the same phone or email."),
    "ignore_words": ("list", "With similar: extra words to ignore when comparing, e.g. [\"traders\", \"enterprise\"]."),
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
    ("Reading the file", '"read": {...}', READ_KEYS),
    ("Duplicate groups", '"duplicate_groups": [{...}]', DUPLICATE_KEYS),
    ("New columns", '"derive": [{...}], one entry per column, by "type"', DERIVE_KEYS),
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
