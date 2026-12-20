"""clean_csv.py - CSV / Excel cleaner with separate settings for each client.

Easy way (the form):
    streamlit run app.py

Command line:
    python clean_csv.py data.csv --client rahim      use clients/rahim.json
    python clean_csv.py data.xlsx --client rahim     Excel works too
    python clean_csv.py data.csv                     detect sales / customers
    python clean_csv.py data.csv --type sales        force a built-in type

You do not need to edit this file for a new client. Make his settings in the
form, or copy a file in the clients/ folder and change it.

The original file is never modified. Every run gets its own output folder.
"""

from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
import argparse
import csv
import json
import re
import sys
import warnings

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill


BASE_DIR = Path(__file__).resolve().parent
CLIENTS_DIR = BASE_DIR / "clients"

TYPES = ["text", "number", "whole_number", "email", "date"]
NUMBER_TYPES = ("number", "whole_number")
ACTIONS = ["reject", "review", "flag", "ignore"]
CASES = ["keep", "title", "lower", "upper"]
COMPARE = ["ignore_case", "exact", "digits_only"]

# "na" is deliberately not here: NA is the country code of Namibia.
# A client's settings can replace this list with "null_words".
DEFAULT_NULL_WORDS = ["n/a", "null", "none", "nan", "-", "#n/a", "<na>"]

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
ROW, FLAGS, REASON = "_source_row", "_flags", "_error_reason"
REVIEW = "_review_reason"
CHANGE_COLUMNS = ["source_row", "record_id", "column", "old_value", "new_value", "action"]


class CleanerError(Exception):
    """A problem the user should read. No traceback needed."""


# =====================================================================
# 1. SETTINGS
# =====================================================================
#
# Settings for one column:
#   type             text, number, whole_number, email, date
#   required_column  false -> it is fine if the file has no such column
#   missing          what to do if the cell is empty:  reject / review / flag / ignore
#   invalid          what to do if the value is wrong: reject / review / flag / ignore
#   duplicate        what to do if the value repeats:  reject / review / flag / ignore
#                    (review marks ALL rows that share the value, the others mark the later ones)
#   negative         what to do if a number is below 0: reject / review / flag / ignore
#   negative_note    the reason to write for a negative number
#   case             keep / title / lower / upper
#   phone            true -> remove spaces, dashes, dots and brackets
#   replace          {"Chittagong": "Chattogram"} (capital letters don't matter on the left)
#   allowed          ["Dhaka", "Sylhet"] -> any other value counts as invalid
#   standardise      true (dates) -> write as YYYY-MM-DD, reading day before month
#   date_formats     with standardise: accept ONLY these formats (plus YYYY-MM-DD),
#                    e.g. ["%d/%m/%Y", "%m-%d-%Y", "%d-%b-%Y"]
#   compare          when are two values "the same": ignore_case / exact / digits_only
#   aliases          other header names for this column, e.g. ["qty"]
#   positive, min, max   for numbers
#   format           for dates, e.g. "%d/%m/%Y"
#
# Settings for the whole file:
#   duplicate_groups  [{"columns": ["email", "phone"], "action": "flag"}]
#   summary           "sales" adds revenue figures
#   null_words        words that mean "empty" for this client

BUILT_IN = {
    "sales": {
        "summary": "sales",
        "columns": {
            "order_id": {"missing": "reject", "duplicate": "reject", "compare": "exact"},
            "product": {"missing": "reject"},
            "quantity": {"type": "whole_number", "positive": True, "aliases": ["qty"],
                         "missing": "reject", "invalid": "reject"},
            "price": {"type": "number", "positive": True, "aliases": ["unit_price"],
                      "missing": "reject", "invalid": "reject"},
        },
    },
    "customers": {
        "columns": {
            "customer_id": {"missing": "reject", "duplicate": "reject", "compare": "exact"},
            "name": {"missing": "reject"},
            "email": {"type": "email", "missing": "flag", "invalid": "flag",
                      "duplicate": "flag"},
            "phone": {"required_column": False},
        },
        "duplicate_groups": [{"columns": ["email", "phone"], "action": "flag"}],
    },
}


def safe_client_name(name):
    clean = re.sub(r"[^\w-]+", "_", str(name).strip().lower()).strip("_")
    if not clean:
        raise CleanerError("Please give the client a name (letters or numbers).")
    return clean


def list_clients():
    return sorted(p.stem for p in CLIENTS_DIR.glob("*.json"))


def load_client(name):
    path = CLIENTS_DIR / f"{safe_client_name(name)}.json"
    if not path.exists():
        raise CleanerError(f"No settings for client '{name}'. Saved clients: "
                           f"{', '.join(list_clients()) or 'none yet'}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise CleanerError(f"'{path.name}' has a typing mistake on line {error.lineno}: {error.msg}")


def save_client(name, settings):
    CLIENTS_DIR.mkdir(exist_ok=True)
    path = CLIENTS_DIR / f"{safe_client_name(name)}.json"
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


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
        for problem in ("missing", "invalid", "duplicate", "negative"):
            if spec.get(problem, "ignore") not in ACTIONS:
                raise CleanerError(f"Column '{column}': {problem} must be one of {ACTIONS}")
    for group in settings.get("duplicate_groups", []):
        if group.get("action", "flag") not in ACTIONS:
            raise CleanerError(f"duplicate_groups: action must be one of {ACTIONS}")
        unknown = [c for c in group["columns"] if c not in columns]
        if unknown:
            raise CleanerError(f'duplicate_groups uses {unknown}, which is not listed under "columns".')
    if settings.get("summary") not in (None, "sales"):
        raise CleanerError('summary must be "sales" or left out.')
    check_inventory_settings(settings)


# =====================================================================
# 2. READING
# =====================================================================

def normalize_header(name):
    return str(name).strip().lower().replace(" ", "_")


def read_csv_rows(path):
    """Return [(line number in the file, [values])], skipping blank lines."""
    for encoding in ("utf-8-sig", "cp1252"):
        rows = []
        try:
            with open(path, newline="", encoding=encoding) as f:
                reader = csv.reader(f, strict=True)
                start = 1
                for values in reader:
                    # Only truly blank lines are skipped. A row like ",,," is real and gets checked.
                    if len(values) > 1 or (values and values[0].strip()):
                        rows.append((start, values))
                    start = reader.line_num + 1
            if encoding != "utf-8-sig":
                print("Note: the file is not UTF-8. Read it as Windows-1252; check special characters.")
            return rows
        except UnicodeDecodeError:
            continue
        except csv.Error as error:
            raise CleanerError(f"The CSV is broken near line {reader.line_num}: {error}")
    raise CleanerError("The file could not be read as text (unknown encoding).")


def cell_to_text(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        if value.time() == datetime.min.time():
            return value.date().isoformat()
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def read_excel_rows(path, sheet):
    try:
        book = load_workbook(path, data_only=True)
    except Exception as error:
        raise CleanerError(f"Could not open the Excel file ({error}).")
    if sheet and sheet not in book.sheetnames:
        raise CleanerError(f"There is no sheet called '{sheet}'. Sheets: {book.sheetnames}")
    ws = book[sheet] if sheet else book.worksheets[0]
    if not sheet and len(book.worksheets) > 1:
        print(f"Note: the file has several sheets. Using '{ws.title}'. Use --sheet to pick another.")
    rows = []
    for number, cells in enumerate(ws.iter_rows(min_row=1, min_col=1, values_only=True), start=1):
        values = [cell_to_text(v) for v in cells]
        if any(v.strip() for v in values):
            rows.append((number, values))
    if rows:  # drop columns that are completely empty, header included
        width = max(len(v) for _, v in rows)
        rows = [(n, v + [""] * (width - len(v))) for n, v in rows]
        keep = [i for i in range(width) if any(v[i].strip() for _, v in rows)]
        rows = [(n, [v[i] for i in keep]) for n, v in rows]
    return rows


def read_table(path, sheet=None):
    """Read a CSV or Excel file as text. The index of the result is the row
    number in the original file, so reports point to the right place."""
    path = Path(path)
    if not path.is_file():
        raise CleanerError(f"Could not find '{path}'.")
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        rows = read_excel_rows(path, sheet)
    elif suffix == ".xls":
        raise CleanerError("This is an old .xls file. Open it in Excel, save it as .xlsx, and try again.")
    else:
        rows = read_csv_rows(path)

    if not rows:
        raise CleanerError(f"'{path.name}' is empty.")
    header = [h.strip() for h in rows[0][1]]
    data = rows[1:]
    if not data:
        raise CleanerError(f"'{path.name}' has headers but no records.")
    if "" in header:
        raise CleanerError(f"Column number {header.index('') + 1} has no name in the header row. "
                           "Give it a name (or remove the extra comma) and try again.")
    seen = [normalize_header(h) for h in header]
    repeated = sorted({h for h in seen if seen.count(h) > 1})
    if repeated:
        raise CleanerError(f"These column names appear more than once: {repeated}. Rename one and try again.")
    wrong = [(n, len(v)) for n, v in data if len(v) != len(header)]
    if wrong:
        examples = "\n".join(f"  line {n}: {count} values" for n, count in wrong[:5])
        raise CleanerError(
            f"{len(wrong)} row(s) do not have the same number of values as the header "
            f"({len(header)} columns):\n{examples}\n"
            "Cleaning them would put data in the wrong columns, so nothing was done. "
            "Look for an extra or missing comma on those lines.")

    return pd.DataFrame([v for _, v in data], columns=header,
                        index=[n for n, _ in data], dtype=object)


# =====================================================================
# 3. MATCHING COLUMNS
# =====================================================================

def match_columns(file_columns, settings):
    """Return ({header in file: settings name}, [required columns not found])."""
    available = {normalize_header(c): c for c in file_columns}
    mapping, missing = {}, []
    for name, spec in settings["columns"].items():
        for candidate in [name] + spec.get("aliases", []):
            found = available.get(normalize_header(candidate))
            if found is not None and found not in mapping:
                mapping[found] = name
                break
        else:
            if spec.get("required_column", True):
                missing.append(name)
    return mapping, missing


def detect_type(file_columns):
    matches = [name for name, s in BUILT_IN.items() if not match_columns(file_columns, s)[1]]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise CleanerError(f"The file matches several types: {matches}. Use --type or --client.")
    raise CleanerError(
        f"I don't recognise this file. Its columns are: {list(file_columns)}\n"
        "Create settings for this client in the form (streamlit run app.py),\n"
        "or use --client <name> if you already made them.")


# =====================================================================
# 4. CLEANING AND CHECKING
# =====================================================================

# 1200 | 1,200 | 1,200.50 | 1,20,000 (lakh style), with an optional sign
GROUPED_NUMBER = re.compile(r"[+-]?(\d{1,3}(,\d{3})+|\d{1,2}(,\d{2})*,\d{3})(\.\d+)?")
CURRENCY = re.compile(r"(?i)^([+-]?)\s*(?:৳|\$|€|£|₹|tk\.?|bdt|usd)\s*|\s*(?:৳|\$|€|£|₹|/-|tk\.?|bdt|usd)$")


def read_number_text(value):
    """'$1,200' -> '1200'. Anything it is not sure about is left alone."""
    text = CURRENCY.sub(lambda m: m.group(1) or "", value).strip()
    if GROUPED_NUMBER.fullmatch(text):
        text = text.replace(",", "")
    if text != value and re.fullmatch(r"[+-]?\d+(\.\d+)?", text):
        return text
    return value


DATE_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
                "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y"]


def standard_date(value, formats=None):
    """Return the date as YYYY-MM-DD (day before month), or None if not sure."""
    text = re.sub(r"[ T]00:00(:00)?$", "", value)
    for pattern in (["%Y-%m-%d"] + list(formats)) if formats else DATE_FORMATS:
        try:
            return datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            pass
    return None


def is_standard_date(value):
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def apply_column_rules(value, spec):
    """Return (new value, what was done). Only for values that are not empty."""
    done = []

    def step(new, what):
        nonlocal value
        if new != value:
            value = new
            done.append(what)

    if spec.get("type") in NUMBER_TYPES:
        step(read_number_text(value), "removed commas / currency symbol")
    if spec.get("type") == "date" and spec.get("standardise"):
        step(standard_date(value, spec.get("date_formats")) or value, "date written as YYYY-MM-DD")
    if spec.get("phone") and re.fullmatch(r"\+?[\d\s()./-]+", value):
        step(re.sub(r"[\s()./-]", "", value), "removed phone separators")
    case = spec.get("case", "keep")
    if case == "title":
        words = " ".join(value.split())
        step(re.sub(r"(^|[\s.\-(])(\w)", lambda m: m.group(1) + m.group(2).upper(), words.lower()),
             "standardised capitalisation / spaces")
    elif case == "lower":
        step(value.lower(), "converted to lowercase")
    elif case == "upper":
        step(value.upper(), "converted to uppercase")
    for wrong, right in spec.get("replace", {}).items():
        if _words(value) == _words(wrong):  # ignores capitals and extra spaces
            step(right, f"replaced using client's rule: {wrong} -> {right}")
            break
    return value, "; ".join(done)


def clean_cells(df, settings):
    """Trim spaces, blank out null words, tidy numbers. Log every change."""
    null_words = {w.strip().lower() for w in settings.get("null_words", DEFAULT_NULL_WORDS)}
    cleaned = df.copy()
    records = []
    id_column = next((c for c in df.columns if normalize_header(c).endswith("_id")), None)
    for column in df.columns:
        spec = settings["columns"].get(column, {})
        values = []
        for row, old in df[column].items():
            new, action = old.strip(), "trimmed spaces"
            if new and new.lower() in null_words:
                new, action = "", "null-like value set to blank"
            elif new:
                new, done = apply_column_rules(new, spec)
                if done:
                    action = done
            if new != old:
                record_id = df.at[row, id_column].strip() if id_column else ""
                records.append([row, record_id, column, old, new, action])
            values.append(new)
        cleaned[column] = values
    return cleaned, pd.DataFrame(records, columns=CHANGE_COLUMNS)


def find_invalid(series, spec):
    kind = spec.get("type", "text")
    bad = pd.Series(False, index=series.index)
    if kind in NUMBER_TYPES:
        numbers = pd.to_numeric(series, errors="coerce").astype(float)
        bad = numbers.isna() | np.isinf(numbers)
        if kind == "whole_number":
            bad |= numbers % 1 != 0
        if spec.get("positive"):
            bad |= numbers <= 0
        if spec.get("min") is not None:
            bad |= numbers < spec["min"]
        if spec.get("max") is not None:
            bad |= numbers > spec["max"]
    elif kind == "email":
        bad = ~series.str.match(EMAIL_PATTERN)
    elif kind == "date" and spec.get("standardise"):
        bad = ~series.map(is_standard_date).astype(bool)
    elif kind == "date":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            bad = pd.to_datetime(series, format=spec.get("format") or "mixed", errors="coerce").isna()
    if spec.get("allowed"):
        bad |= ~series.str.casefold().isin([a.casefold() for a in spec["allowed"]])
    return bad & (series != "")


def comparison_key(series, how):
    if how == "exact":
        return series
    if how == "digits_only":
        return series.str.replace(r"\D", "", regex=True)
    return series.str.casefold().str.split().str.join(" ")


def validate_rows(df, settings):
    """Return (rejects, reviews, flags), each {row: [reasons]}."""
    rejects, reviews, flags = defaultdict(list), defaultdict(list), defaultdict(list)

    def record(rows, reason, action):
        if action == "ignore":
            return
        target = {"reject": rejects, "review": reviews, "flag": flags}[action]
        for row in rows:
            target[row].append(reason)

    present = {c: s for c, s in settings["columns"].items() if c in df.columns}

    for column, spec in present.items():
        record(df.index[df[column] == ""], f"Missing {column}", spec.get("missing", "ignore"))
        record(df.index[find_invalid(df[column], spec)], f"Invalid {column}",
               spec.get("invalid", "ignore"))
        if spec.get("type") in NUMBER_TYPES:
            numbers = pd.to_numeric(df[column], errors="coerce").astype(float)
            record(df.index[(numbers < 0) & np.isfinite(numbers)],
                   spec.get("negative_note") or f"Negative {column}", spec.get("negative", "ignore"))

    checks = [([c], s.get("duplicate", "ignore"), f"Duplicate {c}") for c, s in present.items()]
    for group in settings.get("duplicate_groups", []):
        cols = group["columns"]
        if all(c in present for c in cols):
            checks.append((cols, group.get("action", "flag"),
                           f"Possible duplicate (same {' + '.join(cols)})"))

    # Rejecting checks run first, so a flag never points to a row that is later removed.
    checks.sort(key=lambda check: check[1] != "reject")
    for cols, action, reason in checks:
        if action == "ignore":
            continue
        # "review" compares ALL rows, rejected ones too, so no problem goes unreported.
        candidates = df if action == "review" else df.loc[~df.index.isin(list(rejects))]
        keys = pd.DataFrame(
            {c: comparison_key(candidates[c], present[c].get("compare", "ignore_case")) for c in cols},
            index=candidates.index)
        keys = keys[(keys != "").all(axis=1)]
        same = defaultdict(list)
        for row, key in zip(keys.index, keys.itertuples(index=False, name=None)):
            same[key].append(row)
        for rows in same.values():
            if len(rows) < 2:
                continue
            if action == "review":
                where = ", ".join(map(str, rows[:10]))
                record(rows, f"{reason}, found on rows {where}", action)
            else:
                for row in rows[1:]:
                    record([row], f"{reason}, first seen on row {rows[0]}", action)

    return rejects, reviews, flags


# =====================================================================
# 5. RESULTS
# =====================================================================

def build_results(df, original, settings, rejects, reviews, flags):
    rejected = df.index.isin(list(rejects))
    in_review = df.index.isin(list(reviews)) & ~rejected  # reject wins over review
    processed = df.loc[~rejected & ~in_review].copy()

    # Review rows retain their validation problem, but safe automatic fixes
    # remain useful to the person reviewing them. Rejected rows stay original.
    review = df.loc[in_review].copy()
    review.insert(0, ROW, review.index)
    review[REVIEW] = ["; ".join(reviews[row] + flags.get(row, [])) for row in review.index]
    processed.insert(0, ROW, processed.index)
    processed[FLAGS] = ["; ".join(flags.get(row, [])) for row in processed.index]

    for column, spec in settings["columns"].items():
        kind = spec.get("type")
        if column not in processed.columns or kind not in NUMBER_TYPES:
            continue
        values = processed[column]
        # Convert only if every kept value is good. Flagged bad values stay as they are.
        if not find_invalid(values, spec).any():
            numbers = pd.to_numeric(values, errors="coerce")
            processed[column] = numbers.astype("Int64") if kind == "whole_number" else numbers

    errors = original.loc[rejected].copy()
    errors.insert(0, ROW, errors.index)
    errors[REASON] = ["; ".join(rejects[row] + reviews.get(row, [])) for row in errors.index]
    return processed, review, errors


def add_sales_summary(processed, settings):
    """Add a total_price column and return the revenue figures."""
    specs = settings["columns"]
    quantity = pd.to_numeric(processed["quantity"], errors="coerce").astype(float)
    price = pd.to_numeric(processed["price"], errors="coerce").astype(float)
    usable = ~(find_invalid(processed["quantity"].astype(str), specs["quantity"])
               | find_invalid(processed["price"].astype(str), specs["price"])
               | quantity.isna() | price.isna())
    total = (pd.to_numeric(processed["quantity"], errors="coerce")
             * pd.to_numeric(processed["price"], errors="coerce")).where(usable)
    # Never overwrite a total_price column that the client sent.
    name = "calculated_total_price" if "total_price" in processed.columns else "total_price"
    processed.insert(len(processed.columns), name, total)

    good = pd.DataFrame({"product": processed["product"], "quantity": quantity, "total": total})[usable]
    good = good[good["product"] != ""]
    revenue = float(good["total"].astype(float).sum())
    top_revenue = top_units = "N/A"
    if not good.empty:
        top_revenue = good.groupby("product")["total"].sum().astype(float).idxmax()
        top_units = good.groupby("product")["quantity"].sum().idxmax()
    result = {
        "Total Revenue": round(revenue, 2),
        "Average Sale Value": round(revenue / len(good), 2) if len(good) else 0,
        "Highest Revenue Product": top_revenue,
        "Most Units Sold Product": top_units,
    }
    if (~usable).any():
        result["Rows Left Out Of Revenue"] = int((~usable).sum())
    return result


def new_run_folder(output_folder, label):
    parent = Path(output_folder) / label
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    number = 1
    while True:
        folder = parent / (stamp if number == 1 else f"{stamp}_{number}")
        try:
            folder.mkdir(parents=True)
            return folder
        except FileExistsError:
            number += 1


def write_excel_report(path, sheets, note=None):
    """note: optional text shown in bold above the table on the first sheet."""
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for title, table in sheets.items():
            safe = table.apply(lambda col: col.map(
                lambda v: ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v))
            safe.to_excel(writer, sheet_name=title, index=False)
            ws = writer.sheets[title]
            ws.freeze_panes = "A2"
            for cells in ws.iter_rows():
                for cell in cells:
                    if cell.data_type == "f":  # client text starting with "=" stays text
                        cell.data_type = "s"
            for column_cells in ws.columns:
                width = max(len(str(c.value or "")) for c in column_cells[:500])
                ws.column_dimensions[column_cells[0].column_letter].width = min(width + 3, 60)
        if note:
            ws = writer.sheets[next(iter(sheets))]
            ws.insert_rows(1, 2)
            last = max(ws.max_column, 6)
            ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last)
            cell = ws["A1"]
            cell.value = "Important: " + ILLEGAL_CHARACTERS_RE.sub("", note)
            cell.data_type = "s"
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", start_color="FFF2CC")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            ws.row_dimensions[1].height = 45
            ws.freeze_panes = "A4"


def clean_file(input_file, settings, label, output_folder="output", sheet=None, df=None):
    """Clean one file. Returns a dict with the tables and the output folder."""
    check_settings(settings)
    if df is None:
        df = read_table(input_file, sheet)

    reserved = [c for c in df.columns if c in (ROW, FLAGS, REASON, REVIEW)]
    if reserved:
        raise CleanerError(f"The file already has columns named {reserved}. Rename them and try again.")

    mapping, missing = match_columns(df.columns, settings)
    if missing:
        raise CleanerError(f"The file has no column for: {missing}\nColumns in the file: {list(df.columns)}")
    renamed = df.rename(columns=mapping)
    if renamed.columns.duplicated().any():
        raise CleanerError("After applying the aliases, two columns have the same name. Check the aliases.")

    inv = settings.get("inventory")
    check_inventory_settings(settings, renamed.columns)
    if inv:
        settings = with_number_columns(settings)
    cleaned, changes = clean_cells(renamed, settings)
    if inv:
        cleaned, changes = fill_missing_skus(cleaned, changes, inv)
    rejects, reviews, flags = validate_rows(cleaned, settings)
    processed, review, errors = build_results(cleaned, renamed, settings, rejects, reviews, flags)
    # Only corrections visible in an output file are logged.
    if inv:
        in_cleaned = changes["source_row"].isin(processed.index)
        in_review = changes["source_row"].isin(review.index)
        changes = changes.assign(applied_to=np.where(in_cleaned, "Cleaned file", "Review file"))[in_cleaned | in_review]
        changes = changes.sort_values("source_row", kind="stable").reset_index(drop=True)
        stock_report, outcome = build_inventory(cleaned, processed, review, errors, settings)
        review["sku_used_for_calculation"] = [cleaned.at[row, inv["sku"]] for row in review.index]
        review["counted_in_stock"] = [outcome[row][0] for row in review.index]
        review["how_it_was_treated"] = [outcome[row][1] for row in review.index]
    else:
        changes = changes[changes["source_row"].isin(processed.index)].reset_index(drop=True)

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
    sheets = {"Summary": summary, "Cleaned": processed, "Review": review, "Errors": errors, "Changes": changes}
    if inv:
        tables["inventory"] = stock_report
        stock_report.to_csv(folder / f"{prefix}_inventory.csv", index=False, encoding="utf-8-sig")
        sheets = {"Inventory Report": stock_report, **sheets, "Inventory Rules": inventory_rules_table(settings)}
    write_excel_report(folder / f"{prefix}_report.xlsx", sheets, inv.get("note") if inv else None)

    return {**tables, "folder": folder}


# =====================================================================
# 6. INVENTORY REPORT (only runs if the client's settings have "inventory")
# =====================================================================
#
#   "inventory": {
#     "sku": "product_sku",        product ID column (required)
#     "quantity": "qty",           quantity column (required)
#     "name", "category", "price", "reorder", "date":  column names, optional
#     "group_by": ["warehouse"],   report stock separately for each of these
#     "rows_are":      entries (add them up) / counts (latest count wins) / movements (in and out)
#     "direction":     column that says in or out (movements); leave out if quantities are +/-
#     "negative":      exclude / subtract   (for entries)
#     "valuation":     weighted / latest / none
#     "missing_price": not_valued / average / exclude
#     "fill_sku":      true -> fill a missing SKU when the product name matches exactly one SKU
#     "count_review":  true -> review records with a usable quantity still count in stock
#     "reorder_rule":  latest / highest / fixed   (+ "fixed_level": 10)
#     "low_when":      below / at_or_below
#     "note":          text printed on top of the report
#   }

INV_CHOICES = {
    "rows_are": ["entries", "counts", "movements"],
    "negative": ["exclude", "subtract"],
    "valuation": ["weighted", "latest", "none"],
    "missing_price": ["not_valued", "average", "exclude"],
    "reorder_rule": ["latest", "highest", "fixed"],
    "low_when": ["below", "at_or_below"],
}
INV_COLUMN_KEYS = ["sku", "name", "category", "quantity", "price", "reorder", "date", "direction"]
IN_WORDS = ["in", "stock in", "received", "receive", "purchase", "purchased", "return", "returned"]
OUT_WORDS = ["out", "stock out", "sold", "sale", "issued", "used", "damaged", "lost"]


def check_inventory_settings(settings, columns_in_file=None):
    inv = settings.get("inventory")
    if inv is None:
        return
    for key, allowed in INV_CHOICES.items():
        if inv.get(key, allowed[0]) not in allowed:
            raise CleanerError(f'inventory: "{key}" must be one of {allowed}')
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


def _words(value):
    return " ".join(str(value).split()).casefold()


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


def build_inventory(cleaned, processed, review, errors, settings):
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
        if item["price"] is not None and item["price"] < 0:
            item["price"] = None
        q = item["qty"]
        if not key[0]:
            item["why"] = "no product ID"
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
    if inv.get("fill_sku") and inv.get("name"):
        rules.append(("Missing product ID", "Filled only when the product name matches exactly one existing ID."))
    if inv.get("note"):
        rules.append(("Note", inv["note"]))
    return pd.DataFrame(rules, columns=["Rule", "How it was applied"])


def main():
    parser = argparse.ArgumentParser(description="Clean a CSV or Excel file using a client's settings.")
    parser.add_argument("input_file", help="Path to the .csv or .xlsx file")
    parser.add_argument("output_folder", nargs="?", default="output",
                        help="Folder for the reports (default: output)")
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--client", help="Name of a settings file in the clients folder")
    which.add_argument("--type", choices=list(BUILT_IN), help="Use a built-in file type")
    parser.add_argument("--sheet", help="Excel sheet name (default: the first sheet)")
    args = parser.parse_args()

    try:
        df = read_table(args.input_file, args.sheet)
        if args.client:
            label, settings = safe_client_name(args.client), load_client(args.client)
        else:
            label = args.type or detect_type(df.columns)
            settings = BUILT_IN[label]
            print(f"Using built-in type: {label}")
        result = clean_file(args.input_file, settings, label, args.output_folder, df=df)
    except CleanerError as error:
        print(f"Error: {error}")
        sys.exit(1)
    except PermissionError as error:
        print(f"Error: No permission ({error}). Is the file open in Excel?")
        sys.exit(1)

    for key, value in result["summary"].iloc[0].items():
        print(f"{key:>26}: {value}")
    print(f"\nReports saved in: {result['folder']}")


if __name__ == "__main__":
    main()