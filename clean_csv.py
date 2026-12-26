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

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher
from pathlib import Path
import argparse
import ast
import csv
import json
import operator
import os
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
DEFAULT_NULL_WORDS = ["n/a", "null", "none", "nan", "-", "#n/a", "<na>",
                      # error values Excel writes into a cell
                      "#ref!", "#value!", "#div/0!", "#name?", "#num!", "#null!"]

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
#   strip_time       true (dates, with standardise) -> "2024-07-13 14:08:02" counts as 2024-07-13
#   units            ["pc", "pcs", "nos"] (numbers) -> "25 pcs" is read as 25
#   canonical        ["Accessories", "Home"]  or  "auto"  (text) -> a spelling mistake or
#                    a variant ("Accessory", "Delta Suply") is changed to the closest
#                    correct value, only when exactly one value is clearly the closest.
#                    "auto" learns the correct values from the values that appear often.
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
        canon = spec.get("canonical")
        if canon is not None and canon != "auto" and not (
                isinstance(canon, list) and canon and all(isinstance(c, str) and c.strip() for c in canon)):
            raise CleanerError(f'Column \'{column}\': canonical must be "auto" or a list of words.')
        units = spec.get("units")
        if units is not None and not (isinstance(units, list) and all(isinstance(u, str) and u.strip() for u in units)):
            raise CleanerError(f"Column '{column}': units must be a list of words, e.g. [\"pcs\", \"nos\"].")
        for problem in ("missing", "invalid", "duplicate", "negative"):
            if spec.get(problem, "ignore") not in ACTIONS:
                raise CleanerError(f"Column '{column}': {problem} must be one of {ACTIONS}")
        check_order_column_settings(column, spec, columns)
    for group in settings.get("duplicate_groups", []):
        if group.get("action", "flag") not in ACTIONS:
            raise CleanerError(f"duplicate_groups: action must be one of {ACTIONS}")
        unknown = [c for c in group["columns"] if c not in columns]
        if unknown:
            raise CleanerError(f'duplicate_groups uses {unknown}, which is not listed under "columns".')
    if settings.get("summary") not in (None, "sales", "orders"):
        raise CleanerError('summary must be "sales", "orders" or left out.')
    check_order_settings(settings)
    check_orders_report_settings(settings)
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


BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
ONES = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
BD_PHONE = re.compile(r"01[3-9]\d{8}")


def expand_k(value):
    """'1.25k' -> '1250'. Anything else is left alone."""
    match = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)\s*[kK]", value)
    if not match:
        return value
    return format((Decimal(match.group(1)) * 1000).normalize(), "f")


def drop_zero_fraction(value):
    """'1250.0' -> '1250' (for whole numbers only)."""
    match = re.fullmatch(r"([+-]?\d+)\.0+", value)
    return match.group(1) if match else value


def number_from_words(value):
    """'two' -> '2', 'twenty-one' -> '21', 'two hundred fifty' -> '250'. Not sure -> the value is left alone."""
    words = [w for w in re.split(r"[\s-]+", value.strip().lower()) if w and w != "and"]
    if not words:
        return value
    total = current = 0
    for word in words:
        if word in ONES:
            current += ONES[word]
        elif word in TENS:
            current += TENS[word]
        elif word == "hundred":
            current = max(current, 1) * 100
        else:
            return value
    return str(total + current)


def bd_phone(value):
    """Bangladeshi mobile number -> 01XXXXXXXXX.
    +8801712345678, 8801712345678, 1712345678, 01712-345678, 01712345678.0 are all fixed.
    A number Excel turned into 1.71235E+09 lost its digits and is left alone."""
    text = value.strip()
    if re.search(r"\d[eE][+-]?\d", text):
        return value
    text = re.sub(r"(?<=\d)\.0+$", "", text)
    digits = re.sub(r"[\s()./-]", "", text).lstrip("+")
    if not digits.isdigit():
        return value
    for code in ("00880", "880"):
        if digits.startswith(code) and len(digits) - len(code) == 10:
            digits = "0" + digits[len(code):]
            break
    if len(digits) == 10 and digits[0] == "1":
        digits = "0" + digits
    return digits if BD_PHONE.fullmatch(digits) else value


def format_id(value, fmt):
    """ORD-000123 style: '#123', 'ord-123', 'ORD123' -> 'ORD-000123'. Not sure -> left alone."""
    prefix, width = fmt["prefix"], fmt["digits"]
    core = re.escape(prefix.rstrip("-_ ")) if prefix.rstrip("-_ ") else ""
    match = re.fullmatch(rf"(?i)[#\s]*(?:{core})?[\s_-]*(\d+)", value.strip()) if core else \
        re.fullmatch(r"[#\s]*(\d+)", value.strip())
    if not match or len(match.group(1)) > width:
        return value
    return prefix + match.group(1).zfill(width)


def id_regex(fmt):
    return re.compile(re.escape(fmt["prefix"]) + r"\d{%d}" % fmt["digits"])


def strip_units(value, units):
    """'25 pcs' -> '25' (only when the rest is a plain number)."""
    words = "|".join(re.escape(u.strip()) for u in sorted(units, key=len, reverse=True))
    match = re.fullmatch(rf"(?i)([+-]?\d[\d,]*(?:\.\d+)?)\s*(?:{words})\.?", value)
    return match.group(1) if match else value


DATE_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
                "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y"]


TIME_AT_END = re.compile(r"[ T](?:[01]?\d|2[0-3]):[0-5]\d(:[0-5]\d)?(\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?$")
TIME_24 = re.compile(r"[ T,]+([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?:\.\d+)?\s*(?:Z|[+-]\d{2}:?\d{2})?$")
TIME_12 = re.compile(r"[ T,]+(1[0-2]|0?[1-9]):([0-5]\d)(?::([0-5]\d))?\s*([AaPp])\.?[Mm]\.?$")


def split_time(text):
    """'14 Mar 2025, 6:22:10 PM' -> ('14 Mar 2025', (18, 22, 10)). No time -> (text, None)."""
    match = TIME_12.search(text)
    if match:
        hour = int(match.group(1)) % 12 + (12 if match.group(4).lower() == "p" else 0)
        return text[:match.start()].rstrip(", "), (hour, int(match.group(2)), int(match.group(3) or 0))
    match = TIME_24.search(text)
    if match:
        return text[:match.start()].rstrip(", "), (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))
    return text, None


def standard_date(value, formats=None, strip_time=False, keep_time=False):
    """Return the date as YYYY-MM-DD (day before month), or None if not sure.
    strip_time: a time of day after the date ("2024-07-13 14:08:02") is ignored.
    keep_time:  the time is kept: "2024-07-13 14:08:02". 12-hour times (6:22 PM) work too.
                A time of exactly 00:00:00 is dropped (the cell is just a date)."""
    text = re.sub(r"[ T]00:00(:00)?$", "", value)
    clock = None
    if keep_time:
        text, clock = split_time(text)
    elif strip_time:
        text = TIME_AT_END.sub("", text)
        text, _ = split_time(text)
    for pattern in (["%Y-%m-%d"] + list(formats)) if formats else DATE_FORMATS:
        try:
            result = datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
        if keep_time and clock and clock != (0, 0, 0):
            result += " %02d:%02d:%02d" % clock
        return result
    return None


def excel_serial_to_date(value, keep_time=False):
    """Excel stores dates as numbers: 45730 = 2025-03-14, 45730.765 = 2025-03-14 18:21:36."""
    if not re.fullmatch(r"\d{5}(\.\d+)?", value) or not 20000 <= float(value) <= 80000:
        return value
    number = float(value)
    days, seconds = int(number), round((number - int(number)) * 86400)
    if seconds >= 86400:
        days, seconds = days + 1, 0
    result = (date(1899, 12, 30) + timedelta(days=days)).isoformat()
    if keep_time and seconds:
        result += " %02d:%02d:%02d" % (seconds // 3600, seconds % 3600 // 60, seconds % 60)
    return result


def is_standard_date(value, keep_time=False):
    if keep_time and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", value):
        try:
            datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
            return True
        except ValueError:
            return False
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

    kind = spec.get("type")
    if spec.get("bangla_digits", True) and (kind in NUMBER_TYPES or kind == "date" or spec.get("phone")
                                            or spec.get("id_format")):
        step(value.translate(BANGLA_DIGITS), "Bangla digits written as 0-9")
    if kind in NUMBER_TYPES:
        if spec.get("units"):
            step(strip_units(value, spec["units"]), "removed unit text")
        if spec.get("words"):
            step(number_from_words(value), "number written in words")
        step(read_number_text(value), "removed commas / currency symbol")
        step(expand_k(value), "1.5k written as 1500")
        if kind == "whole_number":
            step(drop_zero_fraction(value), "removed .0")
    if kind == "date" and spec.get("standardise"):
        if spec.get("excel_dates"):
            step(excel_serial_to_date(value, spec.get("keep_time")), "Excel date number written as a date")
        step(standard_date(value, spec.get("date_formats"), spec.get("strip_time"), spec.get("keep_time")) or value,
             "date written as YYYY-MM-DD" + (" HH:MM:SS" if spec.get("keep_time") else ""))
    if spec.get("phone") == "bd":
        step(bd_phone(value), "phone number written as 01XXXXXXXXX")
    elif spec.get("phone") and re.fullmatch(r"\+?[\d\s()./-]+", value):
        step(re.sub(r"[\s()./-]", "", value), "removed phone separators")
    if spec.get("id_format"):
        step(format_id(value, spec["id_format"]), "ID written in the usual form")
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
        column_nulls = null_words | {w.strip().lower() for w in spec.get("null_words", [])}
        default = spec.get("default")
        values = []
        for row, old in df[column].items():
            new, action = old.strip(), "trimmed spaces"
            if new and new.lower() in column_nulls:
                new, action = "", "null-like value set to blank"
            elif new:
                new, done = apply_column_rules(new, spec)
                if done:
                    action = done
            if new == "" and default is not None:
                new, action = str(default), f"empty value replaced by the default ({default})"
            if new != old:
                record_id = df.at[row, id_column].strip() if id_column else ""
                records.append([row, record_id, column, old, new, action])
            values.append(new)
        cleaned[column] = values
    return cleaned, pd.DataFrame(records, columns=CHANGE_COLUMNS)


def spelling_key(text):
    """Capitals, extra spaces, dashes and dots do not matter: 'A.B.C  Traders' -> 'abc traders'."""
    text = str(text).casefold().replace("-", " ").replace("_", " ")
    return " ".join(re.sub(r"[^\w\s]", "", text).split())


def closest_key(key, known, cutoff=0.8, margin=0.05):
    """The one key in `known` that clearly looks like `key`, or None.
    Two close candidates (a tie) mean None: it is better to leave a value than to guess."""
    if key in known:
        return key
    scores = []
    for other in known:
        score = SequenceMatcher(None, key, other).ratio()
        shorter = min(len(key), len(other))
        common = len(os.path.commonprefix([key, other]))
        if shorter >= 4 and common >= max(4, 0.75 * shorter):
            score = max(score, 0.9)
        if score >= cutoff:
            scores.append((score, other))
    scores.sort(reverse=True)
    if scores and (len(scores) == 1 or scores[0][0] - scores[1][0] >= margin):
        return scores[0][1]
    return None


def merge_changes(changes, updates, original):
    """Add later corrections to the change log. updates: [(row, column, new value, what)].
    A cell keeps ONE record: its original value and its final value."""
    if not updates:
        return changes
    changes = changes.copy()
    id_column = next((c for c in original.columns if normalize_header(c).endswith("_id")), None)
    where = {(r, c): i for i, (r, c) in enumerate(zip(changes["source_row"], changes["column"]))}
    new_records = []
    for row, column, value, what in updates:
        i = where.get((row, column))
        if i is not None:
            changes.iat[i, CHANGE_COLUMNS.index("new_value")] = value
            changes.iat[i, CHANGE_COLUMNS.index("action")] = f"{changes.iat[i, CHANGE_COLUMNS.index('action')]}; {what}"
        else:
            record_id = original.at[row, id_column].strip() if id_column else ""
            new_records.append([row, record_id, column, original.at[row, column], value, what])
    if new_records:
        changes = pd.concat([changes, pd.DataFrame(new_records, columns=CHANGE_COLUMNS)], ignore_index=True)
    return changes


def apply_canonical(cleaned, original, changes, settings):
    """Columns with "canonical": change spelling variants to the correct value."""
    cleaned, updates = cleaned.copy(), []
    for column, spec in settings["columns"].items():
        canon = spec.get("canonical")
        if not canon or column not in cleaned.columns:
            continue
        filled = cleaned[column][cleaned[column] != ""]
        if canon == "auto":
            groups = defaultdict(Counter)
            for value in filled:
                groups[spelling_key(value)][value] += 1
            floor = max(3, 0.01 * len(filled))
            known = {k: sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
                     for k, c in groups.items() if sum(c.values()) >= floor and k}
        else:
            known = {spelling_key(c): c.strip() for c in canon}
        if not known:
            continue
        for row, value in filled.items():
            hit = closest_key(spelling_key(value), known)
            if hit is not None and known[hit] != value:
                cleaned.at[row, column] = known[hit]
                updates.append((row, column, known[hit], f"changed to the usual spelling: {value} -> {known[hit]}"))
    return cleaned, merge_changes(changes, updates, original)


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
        keep = bool(spec.get("keep_time"))
        bad = ~series.map(lambda v: is_standard_date(v, keep)).astype(bool)
    elif kind == "date":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            bad = pd.to_datetime(series, format=spec.get("format") or "mixed", errors="coerce").isna()
    if spec.get("allowed"):
        bad |= ~series.str.casefold().isin([a.casefold() for a in spec["allowed"]])
    if spec.get("phone") == "bd":
        bad |= ~series.str.fullmatch(BD_PHONE)
    if spec.get("id_format"):
        bad |= ~series.str.fullmatch(id_regex(spec["id_format"]))
    if spec.get("pattern"):
        bad |= ~series.str.fullmatch(spec["pattern"])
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
            whole = numbers.notna().all() and (numbers % 1 == 0).all()
            if kind == "whole_number" or (spec.get("integer_if_whole") and whole):
                processed[column] = numbers.astype("Int64")
            else:
                processed[column] = numbers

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
    reference = load_reference(settings)
    cleaned, changes = apply_canonical(cleaned, renamed, changes,
                                       with_reference_canonical(settings, reference) if reference is not None else settings)
    findings = {}
    if reference is not None:
        cleaned, changes, findings = apply_reference(cleaned, renamed, changes, settings, reference)
    cleaned, changes = apply_percent(cleaned, renamed, changes, settings)
    cleaned, changes = apply_email_domains(cleaned, renamed, changes, settings)
    held, price_ignored = {}, set()
    if inv:
        cleaned, changes = fill_missing_skus(cleaned, changes, inv)
        cleaned, changes, mismatches = inventory_names(cleaned, renamed, changes, inv)
    rejects, reviews, flags = validate_rows(cleaned, settings)
    add_reference_checks(findings, rejects, reviews, flags)
    run_checks(cleaned, settings, rejects, reviews, flags)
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
    write_excel_report(folder / f"{prefix}_report.xlsx", sheets, inv.get("note") if inv else None)

    return {**tables, "sales_report": sales_tables, "folder": folder}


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
#     "standardise_names": true -> a product name is changed to the usual name of its SKU
#                      when it only differs by capitals, spaces or a small spelling mistake
#     "fill_sku_majority": true -> with fill_sku, a missing SKU is also filled when most
#                      records with that product name (clearly more than 80%) use one SKU
#     "sku_name_check": review / flag / ignore -> a SKU that does not belong to the product
#                      name (this name is nearly always used with another SKU) is reported;
#                      with "review" the record is not counted in stock
#     "outlier_ratio": 5   -> a quantity or price 5 or more times BIGGER than the usual one
#                      for that product (the median) is reported, e.g. an extra zero typed.
#                      Needs 5 or more records of the product. Small values are not reported
#                      because small deliveries and prices are normal.
#     "outlier_action": review / flag (default review; with "review" a strange quantity is
#                      not counted in stock and a strange price is not used in the value)
#     "duplicate_entries": count_all / count_once -> count_once: a record that repeats an
#                      earlier one (same product, date, quantity and price) is not counted again
#   }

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
IN_WORDS = ["in", "stock in", "received", "receive", "purchase", "purchased", "return", "returned"]
OUT_WORDS = ["out", "stock out", "sold", "sale", "issued", "used", "damaged", "lost"]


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



# =====================================================================
# 7. ORDERS AND SALES: reference list, row checks, sales report
# =====================================================================
#
# Column settings (in "columns", next to the older ones):
#   "phone": "bd"              Bangladeshi mobile numbers -> 01XXXXXXXXX (+88, 88, missing 0, .0, Bangla digits);
#                              anything that is still not 01[3-9]XXXXXXXX is invalid
#   "id_format": {"prefix": "ORD-", "digits": 6}    #123, ord-123, ORD123, 123 -> ORD-000123
#   "pattern": "regular expression"                  a value that does not match fully is invalid
#   "default": "0"             an empty (or null-like) value becomes this
#   "null_words": ["nil"]      more words that mean "empty", for this column only
#   "bangla_digits": false     (on by default for numbers, dates, phones, IDs) switch Bangla digit conversion off
#   "words": true              numbers: "two" -> 2
#   "integer_if_whole": true   numbers: write 1250 instead of 1250.0 when every value is whole
#   "keep_time": true          dates: keep the time of day (YYYY-MM-DD HH:MM:SS); 6:22 PM style works too
#   "excel_dates": true        dates: Excel date numbers such as 45730 or 45730.765 become dates
#   "percent_of": {"columns": ["quantity", "unit_price"], "fractions": true, "round_to": 0}
#                              "10%", "10 percent" (and 0.1 if "fractions") become 10% of quantity * unit_price
#   "email_domains": ["gmail.com", "yahoo.com"]      gmial.com -> gmail.com (only a 1-2 letter mistake)
#
# Top-level settings:
#   "reference": {"file": "price_list.csv", "key": "product_sku", "key_column": "product_sku",
#                 "columns": {"product_name": "product_name", "category": "category", "unit_price": "list_price"},
#                 "fill_missing": true, "fill_key_from": "product_name", "canonical": true,
#                 "check": {"unit_price": "review", "product_name": "review"}, "unknown_key": "review",
#                 "tolerance": 0.5}
#   "checks": [ ... ]          row rules, see CHECK_TYPES below
#   "summary": "orders", "orders": {...}             sales report, see build_orders_report

CHECK_TYPES = ["calc", "date_order", "date_range", "conditional", "group_same", "match"]
BINARY_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
PERCENT = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*(?:%|percent|pct)")


def lev(a, b):
    """Number of single-letter changes between two words."""
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]


def record_problem(rejects, reviews, flags, rows, reason, action):
    if action == "ignore":
        return
    target = {"reject": rejects, "review": reviews, "flag": flags}[action]
    for row in rows:
        target[row].append(reason)


def check_order_column_settings(column, spec, columns):
    where = f"Column '{column}'"
    if spec.get("phone") not in (None, False, True, "bd"):
        raise CleanerError(f'{where}: phone must be true, false or "bd".')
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


# ---------------------------------------------------------------- fixes that need other columns
def round_half_up(number, places):
    return number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def apply_percent(cleaned, original, changes, settings):
    """A discount written as 10% (or 0.1) becomes the amount, from quantity * unit_price."""
    cleaned, updates = cleaned.copy(), []
    for column, spec in settings["columns"].items():
        rule = spec.get("percent_of")
        if not rule or column not in cleaned.columns or not all(c in cleaned.columns for c in rule["columns"]):
            continue
        places = rule.get("round_to", 0)
        for row, value in cleaned[column][cleaned[column] != ""].items():
            match = PERCENT.fullmatch(value)
            if match:
                percent = Decimal(match.group(1))
            elif rule.get("fractions") and re.fullmatch(r"0?\.\d+", value) and Decimal(value) > 0:
                percent = Decimal(value) * 100
            else:
                continue
            try:
                base = Decimal(1)
                for other in rule["columns"]:
                    base *= Decimal(cleaned.at[row, other])
            except (ArithmeticError, ValueError):
                continue
            if not base.is_finite():
                continue
            amount = format(round_half_up(base * percent / 100, places), "f")
            cleaned.at[row, column] = amount
            updates.append((row, column, amount, f"percent turned into an amount: {value} of {base:f} = {amount}"))
    return cleaned, merge_changes(changes, updates, original)


def apply_email_domains(cleaned, original, changes, settings):
    """gmial.com -> gmail.com, but only for a domain that is 1-2 letters away from one of the client's domains."""
    cleaned, updates = cleaned.copy(), []
    for column, spec in settings["columns"].items():
        domains = spec.get("email_domains")
        if not domains or column not in cleaned.columns:
            continue
        known = {d.strip().lower() for d in domains}
        keys = {spelling_key(d): d for d in known}
        for row, value in cleaned[column][cleaned[column] != ""].items():
            if value.count("@") != 1:
                continue
            local, domain = value.split("@")
            if domain.lower() in known:
                continue
            hit = closest_key(spelling_key(domain), keys)
            if hit is not None and lev(domain.lower(), keys[hit]) <= 2:
                new = f"{local}@{keys[hit]}"
                cleaned.at[row, column] = new
                updates.append((row, column, new, f"email domain corrected: {domain} -> {keys[hit]}"))
    return cleaned, merge_changes(changes, updates, original)


# ---------------------------------------------------------------- reference list (price list, product list)
def resolve_reference_path(name):
    path = Path(name)
    options = [path] if path.is_absolute() else [Path.cwd() / path, CLIENTS_DIR / path, BASE_DIR / path]
    for option in options:
        if option.is_file():
            return option
    raise CleanerError(f"The reference file '{name}' was not found. Put it in the folder you run the program from, "
                       "in the clients folder, or write its full path in the settings.")


def load_reference(settings):
    rule = settings.get("reference")
    if not rule:
        return None
    table = read_table(resolve_reference_path(rule["file"]), rule.get("sheet"))
    table.columns = [normalize_header(c) for c in table.columns]
    table = table.apply(lambda column: column.str.strip())
    needed = [normalize_header(rule.get("key_column", rule["key"]))] + [normalize_header(c) for c in rule["columns"].values()]
    missing = [c for c in needed if c not in table.columns]
    if missing:
        raise CleanerError(f"The reference file has no column called {missing}. Its columns: {list(table.columns)}")
    return table


def with_reference_canonical(settings, ref):
    """Names and categories in the reference list are the correct spellings."""
    rule = settings["reference"]
    if not rule.get("canonical", True):
        return settings
    columns = {name: dict(spec) for name, spec in settings["columns"].items()}
    for data_column, ref_column in rule["columns"].items():
        spec = columns.get(data_column)
        if spec is None or spec.get("type", "text") in NUMBER_TYPES or spec.get("canonical") or data_column == rule["key"]:
            continue
        values = sorted({v for v in ref[normalize_header(ref_column)] if v})
        if values:
            spec["canonical"] = values
    return {**settings, "columns": columns}


def same_value(current, listed, tolerance):
    try:
        return abs(float(current) - float(listed)) <= tolerance
    except ValueError:
        return spelling_key(current) == spelling_key(listed)


def apply_reference(cleaned, original, changes, settings, ref):
    """Fill empty cells from the reference list and note where the line disagrees with it."""
    rule = settings["reference"]
    key = rule["key"]
    if key not in cleaned.columns:
        raise CleanerError(f"The reference list needs the column '{key}', which this file does not have.")
    key_column = normalize_header(rule.get("key_column", key))
    mapping = {d: normalize_header(r) for d, r in rule["columns"].items() if d in cleaned.columns}
    checks = {c: a for c, a in (rule.get("check") or {}).items() if c in mapping and a != "ignore"}
    tolerance = rule.get("tolerance", 0.5)
    listed = {}
    for _, line in ref.iterrows():
        k = line[key_column].casefold()
        if k and k in listed:
            raise CleanerError(f"The reference file lists '{line[key_column]}' more than once.")
        listed[k] = line
    by_name = defaultdict(set)
    name_column = rule.get("fill_key_from")
    if name_column in mapping:
        for line in listed.values():
            by_name[spelling_key(line[mapping[name_column]])].add(line[key_column])
    cleaned, updates, findings = cleaned.copy(), [], defaultdict(list)
    for row in cleaned.index:
        code = cleaned.at[row, key]
        if code == "" and name_column in mapping and cleaned.at[row, name_column] != "":
            options = by_name.get(spelling_key(cleaned.at[row, name_column]), set())
            if len(options) == 1:
                code = next(iter(options))
                cleaned.at[row, key] = code
                updates.append((row, key, code, "code filled in from the product name, using the reference list"))
        if code == "":
            continue
        line = listed.get(code.casefold())
        if line is None:
            findings[row].append((f"Unknown {key} {code} (not in the reference list)", rule.get("unknown_key", "review")))
            continue
        if code != line[key_column]:
            cleaned.at[row, key] = line[key_column]
            updates.append((row, key, line[key_column], "code written as in the reference list"))
        for data_column, ref_column in mapping.items():
            wanted, current = line[ref_column], cleaned.at[row, data_column]
            if current == "" and wanted != "" and rule.get("fill_missing", True):
                cleaned.at[row, data_column] = wanted
                updates.append((row, data_column, wanted, "empty value filled in from the reference list"))
            elif data_column in checks and current != "" and wanted != "" and not same_value(current, wanted, tolerance):
                if data_column == name_column:
                    reason = f"{key} {line[key_column]} belongs to a different product than '{current}' (the list says '{wanted}')"
                elif re.fullmatch(r"-?\d+(\.\d+)?", current) and re.fullmatch(r"-?\d+(\.\d+)?", wanted):
                    reason = f"{data_column} {current} differs from the list value {wanted} ({key} {code})"
                else:
                    reason = f"{data_column} '{current}' differs from the list value '{wanted}' ({key} {code})"
                findings[row].append((reason, checks[data_column]))
    return cleaned, merge_changes(changes, updates, original), findings


def add_reference_checks(findings, rejects, reviews, flags):
    for row, items in findings.items():
        for reason, action in items:
            record_problem(rejects, reviews, flags, [row], reason, action)


# ---------------------------------------------------------------- row rules ("checks")
def parse_formula(text, where="formula"):
    """Only + - * / ( ), numbers and column names are allowed. Returns (tree, column names used)."""
    try:
        tree = ast.parse(str(text), mode="eval")
    except SyntaxError:
        raise CleanerError(f'{where}: the formula "{text}" cannot be read. Example: quantity * unit_price - discount')
    names = set()

    def walk(node):
        if isinstance(node, ast.Expression):
            walk(node.body)
        elif isinstance(node, ast.BinOp) and type(node.op) in BINARY_OPERATORS:
            walk(node.left)
            walk(node.right)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            walk(node.operand)
        elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            pass
        elif isinstance(node, ast.Name):
            names.add(node.id)
        else:
            raise CleanerError(f'{where}: the formula "{text}" may only use + - * / ( ), numbers and column names.')

    walk(tree)
    return tree, names


def eval_formula(node, numbers):
    if isinstance(node, ast.Expression):
        return eval_formula(node.body, numbers)
    if isinstance(node, ast.BinOp):
        return BINARY_OPERATORS[type(node.op)](eval_formula(node.left, numbers), eval_formula(node.right, numbers))
    if isinstance(node, ast.UnaryOp):
        value = eval_formula(node.operand, numbers)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.Constant):
        return float(node.value)
    return numbers[node.id]


def show_number(value):
    value = float(value)
    return str(int(value)) if value.is_integer() else f"{value:.2f}"


def values_matching(series, wanted):
    """'filled', 'empty', one value or a list of values (capitals do not matter) -> True/False for each row."""
    if wanted == "filled":
        return series != ""
    if wanted == "empty":
        return series == ""
    options = wanted if isinstance(wanted, list) else [wanted]
    return series.str.strip().str.casefold().isin([str(o).strip().casefold() for o in options])


def text_matches(series, wanted):
    """For "match": a list of exact values, or {"starts_with": [...], "contains": [...], "ends_with": [...]}."""
    lower = series.str.strip().str.casefold()
    if not isinstance(wanted, dict):
        options = wanted if isinstance(wanted, list) else [wanted]
        return lower.isin([str(o).strip().casefold() for o in options])
    result = pd.Series(False, index=series.index)
    for how, words in wanted.items():
        for word in words:
            word = str(word).casefold()
            result |= {"starts_with": lower.str.startswith(word), "contains": lower.str.contains(word, regex=False),
                       "ends_with": lower.str.endswith(word)}[how]
    return result & (lower != "")


def run_checks(cleaned, settings, rejects, reviews, flags):
    for rule in settings.get("checks", []):
        action = rule.get("action", "review")
        if action == "ignore":
            continue
        kind = rule["type"]

        def report(rows, reason):
            record_problem(rejects, reviews, flags, rows, rule.get("reason") or reason, action)

        if kind == "calc":
            tolerance = rule.get("tolerance", 0.01)
            formulas = [parse_formula(t) for t in (rule.get("formulas") or [rule["formula"]])]
            names = {rule["target"]}.union(*(n for _, n in formulas))
            if not names <= set(cleaned.columns):
                continue
            numbers = {c: pd.to_numeric(cleaned[c], errors="coerce").astype(float) for c in names}
            results = [eval_formula(tree, numbers) for tree, _ in formulas]
            target = numbers[rule["target"]]
            usable = pd.Series(True, index=cleaned.index)
            for c in names:
                usable &= numbers[c].notna()
            fits = pd.Series(False, index=cleaned.index)
            for result in results:
                usable &= np.isfinite(result)
                fits |= (target - result).abs() <= tolerance
            for row in cleaned.index[usable & ~fits]:
                expected = " or ".join(show_number(r[row]) for r in results)
                reason = f"{rule['target']} is {show_number(target[row])}, but the calculation gives {expected}"
                record_problem(rejects, reviews, flags, [row], (rule.get("reason") + ": " if rule.get("reason") else "") + reason, action)
        elif kind == "date_order":
            first, then = rule["first"], rule["then"]
            if first not in cleaned.columns or then not in cleaned.columns:
                continue
            a, b = cleaned[first].str[:10], cleaned[then].str[:10]
            ok = a.map(is_standard_date) & b.map(is_standard_date)
            for row in cleaned.index[ok & (b < a)]:
                report([row], f"{then} ({b[row]}) is before {first} ({a[row]})")
        elif kind == "date_range":
            column = rule["column"]
            if column not in cleaned.columns:
                continue
            dates = cleaned[column].str[:10]
            valid = dates.map(is_standard_date)
            limit = lambda v: date.today().isoformat() if v == "today" else str(v)
            if "min" in rule:
                for row in cleaned.index[valid & (dates < limit(rule["min"]))]:
                    report([row], f"{column} {dates[row]} is before {limit(rule['min'])}")
            if "max" in rule:
                for row in cleaned.index[valid & (dates > limit(rule["max"]))]:
                    report([row], f"{column} {dates[row]} is after {limit(rule['max'])}")
        elif kind == "conditional":
            if not set(rule["if"]) | set(rule["then"]) <= set(cleaned.columns):
                continue
            applies = pd.Series(True, index=cleaned.index)
            for column, wanted in rule["if"].items():
                applies &= values_matching(cleaned[column], wanted)
            broken = {row: [] for row in cleaned.index[applies]}
            for column, wanted in rule["then"].items():
                series = cleaned[column]
                if isinstance(wanted, dict):
                    lower = series.str.casefold()
                    if "not_contains" in wanted:
                        ok = ~pd.concat([lower.str.contains(str(w).casefold(), regex=False)
                                         for w in wanted["not_contains"]], axis=1).any(axis=1)
                    else:
                        ok = pd.concat([lower.str.contains(str(w).casefold(), regex=False)
                                        for w in wanted["contains_any"]], axis=1).any(axis=1)
                else:
                    ok = values_matching(series, wanted)
                for row in cleaned.index[applies & ~ok]:
                    broken[row].append(f"{column} is '{series[row]}'" if series[row] else f"{column} is empty")
            for row, problems in broken.items():
                if problems:
                    report([row], f"{rule.get('reason') or 'Rule broken'}: " + ", ".join(problems))
        elif kind == "group_same":
            key, columns = rule["key"], rule["columns"]
            if key not in cleaned.columns or not set(columns) <= set(cleaned.columns):
                continue
            groups = defaultdict(list)
            for row, value in comparison_key(cleaned[key], "ignore_case").items():
                if value != "":
                    groups[value].append(row)
            for rows in groups.values():
                if len(rows) < 2:
                    continue
                for column in columns:
                    seen = {r: " ".join(cleaned.at[r, column].casefold().split()) for r in rows if cleaned.at[r, column] != ""}
                    counts = Counter(seen.values()).most_common()
                    if len(counts) < 2:
                        continue
                    if counts[0][1] > counts[1][1] and not rule.get("all_rows"):
                        odd = [r for r, v in seen.items() if v != counts[0][0]]
                        usual = next(cleaned.at[r, column] for r, v in seen.items() if v == counts[0][0])
                        detail = f"usually '{usual}'"
                    else:
                        odd, detail = list(seen), "the rows disagree"
                    for row in odd:
                        report([row], f"{column} '{cleaned.at[row, column]}' is not the same on every row with {key} "
                                      f"{cleaned.at[rows[0], key]} ({detail}; rows {', '.join(map(str, rows[:6]))})")
        elif kind == "match":
            tests = rule.get("any") or rule.get("all")
            if not set(tests) <= set(cleaned.columns):
                continue
            hits = [text_matches(cleaned[c], w) for c, w in tests.items()]
            mask = pd.concat(hits, axis=1).any(axis=1) if rule.get("any") else pd.concat(hits, axis=1).all(axis=1)
            for row in cleaned.index[mask]:
                report([row], "Matches a rule: " + ", ".join(f"{c} = '{cleaned.at[row, c]}'" for c in tests))


# ---------------------------------------------------------------- orders report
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


def build_orders_report(processed, review, errors, settings):
    """Sales tables from the CLEANED file only. Returns ({sheet name: table}, values for the summary)."""
    cfg = settings["orders"]
    top = int(cfg.get("top", 10))
    sold_words = [w.casefold() for w in cfg.get("sold_when", ["Delivered"])]
    returned_words = [w.casefold() for w in cfg.get("returned", ["Returned"])]
    cancelled_words = [w.casefold() for w in cfg.get("cancelled", ["Cancelled"])]
    present = lambda key: cfg.get(key) if cfg.get(key) in processed.columns else None
    number = lambda column: pd.to_numeric(processed[column], errors="coerce").astype(float)
    quantity, price = number(cfg["quantity"]), number(cfg["price"])
    discount = number(present("discount")).fillna(0) if present("discount") else 0
    net = quantity * price - discount
    status = processed[cfg["status"]].str.strip().str.casefold()
    sold = status.isin(sold_words) & net.notna()
    order_id = processed[present("order_id")] if present("order_id") else None
    orders_in = lambda mask: int(order_id[mask & (order_id != "")].nunique()) if order_id is not None else int(mask.sum())

    def breakdown(column, label, rows=None, month=False):
        if not column:
            return None
        group = processed[column].str[:7] if month else processed[column]
        usable = sold & (group != "")
        if month:
            usable &= group.str.fullmatch(r"\d{4}-\d{2}")
        frame = pd.DataFrame({label: group[usable], "net": net[usable], "units": quantity[usable]})
        if order_id is not None:
            frame["order"] = order_id[usable]
        out = frame.groupby(label).agg(**{"Net sales": ("net", "sum"), "Units": ("units", "sum"),
                                          **({"Orders": ("order", "nunique")} if order_id is not None else {})})
        out = out.sort_index() if month else out.sort_values("Net sales", ascending=False, kind="stable")
        return out.head(rows).round(2).reset_index() if len(out) else out.reset_index()

    sold_orders, returned_orders = orders_in(sold), orders_in(status.isin(returned_words))
    cancelled_orders, all_orders = orders_in(status.isin(cancelled_words)), orders_in(pd.Series(True, index=processed.index))
    net_total = float(net[sold].sum())
    kpis = [("Net sales", round(net_total, 2), "quantity x unit price - discount, for lines whose status counts as sold "
                                                 "(" + ", ".join(cfg.get("sold_when", ["Delivered"])) + "); shipping is not included"),
            ("Units sold", round(float(quantity[sold].sum()), 2), "")]
    values = {"Net Sales": round(net_total, 2)}
    if order_id is not None:
        kpis += [("Orders sold", sold_orders, ""), ("Orders returned", returned_orders, ""),
                 ("Orders cancelled", cancelled_orders, ""), ("All orders in the cleaned file", all_orders, "")]
        if sold_orders + returned_orders:
            rate = returned_orders / (sold_orders + returned_orders)
            kpis.append(("Return rate", round(rate, 4), "returned orders / (sold + returned orders)"))
            values["Return Rate"] = round(rate, 4)
        if all_orders:
            rate = cancelled_orders / all_orders
            kpis.append(("Cancellation rate", round(rate, 4), "cancelled orders / all orders"))
            values["Cancellation Rate"] = round(rate, 4)
        if sold_orders:
            if present("line_total"):
                per_order = number(present("line_total"))[sold].groupby(order_id[sold]).sum()
                note = "average of the line totals of each sold order (shipping included)"
            else:
                per_order = net[sold].groupby(order_id[sold]).sum()
                note = "average net sales of each sold order"
            kpis.append(("Average order value", round(float(per_order.mean()), 2), note))
            values["Average Order Value"] = round(float(per_order.mean()), 2)
        if present("coupon") and all_orders:
            used = order_id[(processed[present("coupon")] != "") & (order_id != "")].nunique()
            kpis.append(("Coupon usage rate", round(used / all_orders, 4), "orders with a coupon / all orders"))
        if present("customer"):
            per_customer = order_id[(processed[present("customer")] != "") & (order_id != "")].groupby(
                processed[present("customer")]).nunique()
            if len(per_customer):
                kpis.append(("Repeat customer rate", round(float((per_customer >= 2).mean()), 4),
                             "customers with 2 or more orders / all customers"))
    kpis += [("Lines in the review file (not in this report)", len(review), "they are counted once they are checked"),
             ("Lines rejected (not in this report)", len(errors), "")]
    tables = {"Sales KPIs": pd.DataFrame(kpis, columns=["Measure", "Value", "How it is worked out"])}
    for column, label, title, month in ((present("date"), "Month", "Sales by month", True),
                                        (present("channel"), "Channel", "Sales by channel", False),
                                        (present("category"), "Category", "Sales by category", False),
                                        (present("city"), "City", "Top cities", False),
                                        (present("product"), "Product", "Top products", False)):
        table = breakdown(column, label, top if title.startswith("Top") else None, month)
        if table is not None:
            tables[title] = table
    if order_id is not None:
        counts = pd.DataFrame({"Status": processed[cfg["status"]], "order": order_id})
        counts = counts[(counts["Status"] != "") & (counts["order"] != "")]
        tables["Orders by status"] = (counts.groupby("Status")["order"].nunique().rename("Orders")
                                      .sort_values(ascending=False).reset_index())
    return tables, values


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