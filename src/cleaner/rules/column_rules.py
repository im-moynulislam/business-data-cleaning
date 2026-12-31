"""Applies the per-column settings to every cell and logs each change."""

import re

import pandas as pd

from cleaner.constants import CHANGE_COLUMNS, DEFAULT_NULL_WORDS, EMAIL_PATTERN, NUMBER_TYPES
from cleaner.io.readers import normalize_header
from cleaner.rules.dates import excel_serial_to_date, standard_date
from cleaner.rules.email import split_email_list
from cleaner.rules.ids import format_id
from cleaner.rules.numbers import BANGLA_DIGITS, drop_zero_fraction, expand_k, number_from_words, read_number_text, strip_units
from cleaner.rules.company import company_name
from cleaner.rules.geo import format_country, format_postal, format_state, to_iso2
from cleaner.rules.intl_phone import format_phone
from cleaner.rules.names import job_title_case, name_case, strip_honorific
from cleaner.rules.phone import bd_phone, looks_like_several, safe_to_strip, split_phone_list
from cleaner.rules.spelling import _words
from cleaner.rules.web import clean_url
from cleaner.rules.unicode import tidy_unicode


def apply_column_rules(value, spec, country=""):
    """Return (new value, what was done). Only for values that are not empty.
    country: ISO2 code, '' when empty (default_country allowed), or None when filled but unrecognised."""
    done = []

    def step(new, what):
        nonlocal value
        if new != value:
            value = new
            done.append(what)

    kind = spec.get("type")
    resolved_country = "" if country is None else (country or to_iso2(spec.get("default_country", "")))
    if kind == "email":
        email_parts = split_email_list(value)
        if email_parts is not None:
            if all(re.match(EMAIL_PATTERN, p) for p in email_parts):
                step(";".join(email_parts), "multiple email addresses cleaned and separated with ;")
            else:
                return value, "; ".join(done)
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
        new_phone = bd_phone(value)
        what = ("multiple phone numbers written as 01XXXXXXXXX"
                if (";" in new_phone and new_phone != value)
                else "phone number written as 01XXXXXXXXX")
        step(new_phone, what)
    elif spec.get("phone") == "intl":
        if country is not None:
            new_phone = format_phone(value, resolved_country, spec.get("phone_format", "e164"))
            what = ("multiple phone numbers written in the international form"
                    if (re.search(r";(?!ext=)", new_phone, re.I) and new_phone != value)
                    else "phone number written in the international form")
            step(new_phone, what)
    elif spec.get("phone"):
        phone_parts = split_phone_list(value)
        if phone_parts is not None:
            if all(re.fullmatch(r"\+?[\d\s()./-]+", p) and safe_to_strip(p) for p in phone_parts):
                step(";".join(re.sub(r"[\s()./-]", "", p) for p in phone_parts),
                     "multiple phone numbers cleaned and separated with ;")
        elif not looks_like_several(value) and re.fullmatch(r"\+?[\d\s()./-]+", value) and safe_to_strip(value):
            step(re.sub(r"[\s()./-]", "", value), "removed phone separators")
    if spec.get("id_format"):
        step(format_id(value, spec["id_format"]), "ID written in the usual form")
    if spec.get("company"):
        step(company_name(value, spec.get("keep_caps", []), spec.get("drop_the", False)), "company name tidied (ending, capitals, spaces)")
    if spec.get("url"):
        step(clean_url(value, spec["url"]), "web address tidied")
    if spec.get("country"):
        step(format_country(value, spec["country"]), "country written in one standard way")
    if spec.get("state") and country is not None:
        step(format_state(value, spec["state"], resolved_country),
             "state / province written in one standard way")
    if spec.get("postal_code") and country is not None:
        step(format_postal(value, resolved_country), "postal code written in the usual form")
    if spec.get("strip_titles"):
        step(strip_honorific(value), "title (Mr, Ms, Dr ...) removed from the name")
    case = spec.get("case", "keep")
    if case == "name":
        step(name_case(value), "name written with proper capitals")
    elif case == "job_title":
        step(job_title_case(value), "job title written with proper capitals")
    elif case == "title":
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


# Column names that mean an identifier: their spaces are never touched.
ID_NAME = re.compile(r"(^|_)(id|uuid|guid|sku|code|ref|reference|number|no|key|barcode|serial|licen[cs]e)($|_)")
OWN_FORMAT = ("phone", "id_format", "postal_code", "url", "country", "state", "canonical", "percent")


def header_words(column):
    """'RecordID', 'record-id' and 'Record ID' all become 'record_id'."""
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", str(column))
    return re.sub(r"[\W_]+", "_", text.casefold()).strip("_")


def _ordinary_text(column, spec):
    """True for a plain text column: no format rule of its own and not an identifier."""
    if spec.get("type") not in (None, "text") or any(spec.get(k) for k in OWN_FORMAT):
        return False
    return spec.get("compare") != "exact" and not ID_NAME.search(header_words(column))


def _owned_elsewhere(settings):
    """Columns whose values a later rule writes (inventory name, price list)."""
    owned = {(settings.get("inventory") or {}).get("name")}
    reference = settings.get("reference") or []
    for rule in reference if isinstance(reference, list) else [reference]:
        owned |= set(rule.get("columns", {}))
    return owned


def clean_cells(df, settings):
    """Trim spaces, blank out null words, tidy numbers. Log every change."""
    null_words = {w.strip().lower() for w in settings.get("null_words", DEFAULT_NULL_WORDS)}
    cleaned = df.copy()
    tidy = bool(settings.get("unicode_cleanup"))
    owned = _owned_elsewhere(settings)
    records = []
    id_column = next((c for c in df.columns if normalize_header(c).endswith("_id")), None)
    row_countries = {
        c: {row: (None if raw and not to_iso2(raw) else to_iso2(raw)) for row, raw in df[c].str.strip().items()}
        for c in {s["country_column"] for s in settings["columns"].values() if s.get("country_column") in df.columns}
    }
    record_ids = df[id_column].str.strip().to_dict() if id_column else {}
    for column in df.columns:
        spec = settings["columns"].get(column, {})
        column_nulls = null_words | {w.strip().lower() for w in spec.get("null_words", [])}
        default = spec.get("default")
        ordinary = column not in owned and _ordinary_text(column, spec)
        countries = row_countries.get(spec.get("country_column"), {})
        values = []
        for row, old in df[column].items():
            text = tidy_unicode(old) if tidy else old
            new, action = text.strip(), "trimmed spaces"
            if new != old.strip():
                action = "removed hidden / look-alike characters"
            if new and new.lower() in column_nulls:
                new, action = "", "null-like value set to blank"
            elif new:
                new, done = apply_column_rules(new, spec, countries.get(row, ""))
                if done:
                    action = done
                if ordinary and "  " in new:  # only spaces: line breaks stay
                    new = re.sub(" {2,}", " ", new)
                    action = f"{done}; repeated spaces made one" if done else "repeated spaces made one"
            if new == "" and default is not None:
                new, action = str(default), f"empty value replaced by the default ({default})"
            if new != old:
                records.append([row, record_ids.get(row, ""), column, old, new, action])
            values.append(new)
        cleaned[column] = values
    return cleaned, pd.DataFrame(records, columns=CHANGE_COLUMNS)
