"""Applies the per-column settings to every cell and logs each change."""

import re

import pandas as pd

from cleaner.constants import CHANGE_COLUMNS, DEFAULT_NULL_WORDS, NUMBER_TYPES
from cleaner.io.readers import normalize_header
from cleaner.rules.dates import excel_serial_to_date, standard_date
from cleaner.rules.ids import format_id
from cleaner.rules.numbers import BANGLA_DIGITS, drop_zero_fraction, expand_k, number_from_words, read_number_text, strip_units
from cleaner.rules.phone import bd_phone
from cleaner.rules.spelling import _words
from cleaner.rules.unicode import tidy_unicode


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
    tidy = bool(settings.get("unicode_cleanup"))
    records = []
    id_column = next((c for c in df.columns if normalize_header(c).endswith("_id")), None)
    record_ids = df[id_column].str.strip().to_dict() if id_column else {}
    for column in df.columns:
        spec = settings["columns"].get(column, {})
        column_nulls = null_words | {w.strip().lower() for w in spec.get("null_words", [])}
        default = spec.get("default")
        values = []
        for row, old in df[column].items():
            text = tidy_unicode(old) if tidy else old
            new, action = text.strip(), "trimmed spaces"
            if new != old.strip():
                action = "removed hidden / look-alike characters"
            if new and new.lower() in column_nulls:
                new, action = "", "null-like value set to blank"
            elif new:
                new, done = apply_column_rules(new, spec)
                if done:
                    action = done
            if new == "" and default is not None:
                new, action = str(default), f"empty value replaced by the default ({default})"
            if new != old:
                records.append([row, record_ids.get(row, ""), column, old, new, action])
            values.append(new)
        cleaned[column] = values
    return cleaned, pd.DataFrame(records, columns=CHANGE_COLUMNS)
