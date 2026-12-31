"""Checks that keep the profiler's suggestions safe (TASK 25).

A rule that CHANGES data is suggested only with strong evidence. When the evidence is weak the
profiler suggests nothing and asks the owner a question ("Please confirm" in profile.md).
Questions name columns only, never values."""

import re

import pandas as pd

from cleaner.constants import CHANGE_COLUMNS
from cleaner.io.readers import normalize_header
from cleaner.rules.column_rules import header_words
from cleaner.rules.geo import CA_PROVINCES, POSTAL, REGIONS, US_STATES, format_state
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


def _share(values, test):
    return sum(1 for v in values if test(v)) / len(values)


def _state_country(values):
    """US or CA when at least 90% of the values are its states, and Australia does not explain them as well."""
    shares = {c: _share(values, lambda v: format_state(v, "abbr", c) in REGIONS[c]) for c in ("US", "CA", "AU")}
    for country in ("US", "CA"):
        if shares[country] >= 0.9 and shares[country] > shares["AU"]:
            return country
    return ""


def _postal_shape(values):
    """"GB", "CA" or "5 digits" when at least 90% of the values have that form, else ""."""
    for shape, pattern in (("GB", POSTAL["GB"][0].replace(" ", " ?")), ("CA", POSTAL["CA"][0].replace(" ", " ?")),
                           ("5 digits", POSTAL["US"][0])):
        if _share(values, lambda v: re.fullmatch(pattern, v.upper())) >= 0.9:
            return shape
    return ""


def phone_country(df, null_words):
    """(ISO2, evidence) from the state / province and postal code columns, or None. Phone digits are
    never looked at. A country column, or evidence that is mixed or unclear, means None.
    Five digits alone are not evidence (France, Germany ...): only a column called "zip" counts as US."""
    found, five_digits, evidence = set(), False, []
    for column in df.columns:
        words = set(normalize_header(column).split("_"))
        if words & {"country", "nation", "pays"}:
            return None
        state = bool(words & {"state", "province"})
        postal = any(re.search(r"zip|postal|postcode", w) for w in words)
        if not (state or postal):
            continue
        values = [v.strip() for v in df[column].astype(str) if v.strip() and v.strip().lower() not in null_words]
        if not values:
            continue
        country = _state_country(values) if state else _postal_shape(values)
        if not country:
            return None
        if country == "5 digits":
            five_digits = True
            if not any(w.startswith("zip") for w in words):
                continue
            country = "US"
        found.add(country)
        what = {"US": "US states" if state else "US ZIP codes", "CA": "Canadian provinces" if state else
                "Canadian postal codes", "GB": "UK postcodes"}[country]
        evidence.append(f"at least 90% of the values in '{column}' are {what}")
    if len(found) != 1 or (five_digits and found != {"US"}):
        return None
    return found.pop(), " and ".join(evidence)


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
        if spec.get("phone") is True:
            lines.append(f'{name}: which country are these phone numbers from? For now only spaces, dashes and '
                         'brackets are removed. Change to "phone": "intl" and add "default_country".')
        elif "default_country" in spec:
            code, why = profile["phone_country"]
            lines.append(f'{name}: "default_country": "{code}" was suggested because {why}. Is that the '
                         'country of the phone numbers written without + ?')
        elif not column.get("all_plus"):
            lines.append(f'{name}: some numbers have no + country code. Which "default_country" should they get?')
    return lines
