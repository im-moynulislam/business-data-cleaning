"""Checks that keep the profiler's suggestions safe (TASK 25).

A rule that CHANGES data is suggested only with strong evidence. When the evidence is weak the
profiler suggests nothing and asks the owner a question ("Please confirm" in profile.md).
Questions name columns only, never values."""

import re

import pandas as pd

from cleaner.constants import CHANGE_COLUMNS
from cleaner.rules.column_rules import header_words
from cleaner.rules.numbers import BANGLA_DIGITS, read_number_text
from cleaner.rules.spelling import apply_canonical

ORG_ALONE = {"company", "organisation", "organization", "org", "business", "employer", "firm", "dba"}
ORG_LAST = {"company", "organisation", "organization", "employer", "firm"}  # 'client_company'
ORG_HEADERS = {"account_name", "trade_name", "trading_name", "raison_sociale"}
NOT_A_NAME = ("id", "number", "code", "category", "type", "status", "date", "count")
NEVER_NEGATIVE = {"latitude", "longitude", "lat", "lon", "lng", "long", "coordinate", "coordinates", "coord",
                  "balance", "change", "difference", "diff"}
ADDRESS_WORDS = {"apt", "suite", "unit", "floor", "building", "house", "street", "account"}
ALWAYS_TEXT = {"zip", "zipcode", "postal", "postcode", "licence", "license", "id"}
AMOUNT_WORDS = {"price", "cost", "amount", "total", "count", "qty", "quantity", "area", "sold", "balance"}
PERSON_CONTACT = re.compile(r"(^|_)(contact_name|contact_person)($|_)")
PLAIN = re.compile(r"[+-]?(\d+(\.\d+)?|\.\d+)")


def _words(name):
    return [w for w in header_words(name).split("_") if w]


def says_not_a_name(name):
    """id, number, code, category, type ...: the column is clearly not a company name."""
    return any(w.endswith("id") or (w != "account" and w.rstrip("s").endswith(NOT_A_NAME)) for w in _words(name))


def is_company_column(name, values):
    """True only for a column that holds company names."""
    words = [w for w in _words(name) if not w.isdigit()]
    header = "_".join(words)
    if says_not_a_name(name):
        return False
    numbers = sum(1 for v in values if not any(c.isalpha() for c in v))
    if not words or numbers > 0.5 * len(values):
        return False
    return (header in ORG_ALONE or header in ORG_HEADERS or (words[-1] in ORG_LAST and "of" not in words)
            or (bool(ORG_ALONE & set(words)) and "name" in words)
            or bool(re.fullmatch(r"(company|business|organi[sz]ation|employer|firm)name", header)))


def never_a_number(name):
    """apt, unit, zip, licence, account and id columns are text even when they hold digits."""
    words = set(_words(name))
    if words & ALWAYS_TEXT:
        return True
    return bool(words & ADDRESS_WORDS) and not words & AMOUNT_WORDS  # 'unit_price' is a number


def is_address_part(name):
    """apt, unit, building ... : 'B12' there is a flat, not an ID to be padded."""
    return bool(set(_words(name)) & (ADDRESS_WORDS - {"account"}))


def plain_number(text):
    return bool(PLAIN.fullmatch(read_number_text(text.translate(BANGLA_DIGITS).strip())))


def negative_is_wrong(name, negatives, numbers):
    """A negative value is only suspicious where it is rare and not normal for the column."""
    return not NEVER_NEGATIVE & set(_words(name)) and negatives <= 0.05 * numbers


def is_bd_international(values):
    """At least 95% of the numbers are written with the Bangladesh country code."""
    hits = sum(1 for v in values if re.sub(r"[\s().-]", "", v).startswith(("+880", "00880")))
    return bool(values) and hits >= 0.95 * len(values)


def one_case(values):
    """At least 95% of the values are all capitals or all small letters."""
    letters = [v for v in values if any(c.isalpha() for c in v)]
    single = sum(1 for v in letters if v != v.title() and (v == v.upper() or v == v.lower()))
    return bool(letters) and single >= 0.95 * len(letters)


def is_person_contact(name):
    return bool(PERSON_CONTACT.search(header_words(name)))


def _plain_spelling(text):
    return " ".join(text.casefold().split())


def canonical_advice(name, values):
    """"yes": "canonical": "auto" would change capitals and spaces only.
    "ask": there are such variants, but it would change spelling or punctuation too. "no": neither."""
    if never_a_number(name) or {"code", "sku", "ref", "number", "no"} & set(_words(name)):
        return "no"
    if any(len(v) > 40 or "|" in v or ";" in v for v in values):
        return "no"
    if sum(1 for v in values if any(c.isalpha() for c in v)) < 0.95 * len(values):
        return "no"
    if len({_plain_spelling(v) for v in values}) == len(set(values)):
        return "no"  # no value is written two ways
    before = pd.DataFrame({"column": values})
    after, _ = apply_canonical(before, before, pd.DataFrame(columns=CHANGE_COLUMNS),
                               {"columns": {"column": {"canonical": "auto"}}})
    changed = [(old, new) for old, new in zip(before["column"], after["column"]) if old != new]
    if changed and all(_plain_spelling(old) == _plain_spelling(new) for old, new in changed):
        return "yes"
    return "ask"


def questions(profile, settings):
    """The lines of "Please confirm"."""
    lines = []
    for column in profile["columns"]:
        name, spec = column["column"], settings["columns"].get(column["key"], {})
        lines += [f"{name}: {text}" for text in column.get("questions", [])]
        if spec.get("type") == "email":
            lines.append(f'{name}: should obvious typos such as gmial.com be corrected? If yes, add "email_typos": true.')
        if column["kind"] != "phone" or "country_column" in spec or spec.get("phone") == "bd":
            continue
        if "phone" not in spec:
            lines.append(f'{name}: which country are these phone numbers from? No phone rule was suggested. '
                         'Add "phone": "intl" and "default_country".')
        elif not column.get("all_plus"):
            lines.append(f'{name}: some numbers have no + country code. Which "default_country" should they get?')
    return lines
