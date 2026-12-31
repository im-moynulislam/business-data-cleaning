"""Studying a file before cleaning it: what is in each column, what looks wrong,
and a first settings file that fits the data."""

import json
import re
import statistics
from collections import Counter
from datetime import date

import pandas as pd

from cleaner.constants import DEFAULT_NULL_WORDS, EMAIL_PATTERN
from cleaner.errors import CleanerError
from cleaner.io.merge import read_and_stack
from cleaner.io.readers import GARBLED, normalize_header
from cleaner.io.writers import new_run_folder, write_excel_report
from cleaner.profile_safety import (canonical_advice, is_address_part, is_bd_international, is_company_column,
                                    is_person_contact, negative_is_wrong, never_a_number, one_case, plain_number, questions,
                                    phone_country, says_not_a_name)
from cleaner.rules.email_kinds import is_disposable, is_role
from cleaner.rules.geo import format_state, is_state, to_iso2
from cleaner.rules.web import clean_url, is_url
from cleaner.rules.company import consolidate
from cleaner.rules.dates import NUMERIC_DATE, TEXT_FORMATS, date_format_list, detect_date_order, split_time, standard_date, excel_serial_to_date
from cleaner.rules.numbers import BANGLA_DIGITS, number_from_words, read_number_text
from cleaner.rules.phone import BD_PHONE, bd_phone
from cleaner.rules.unicode import ODD

NULLISH = {"n/a", "na", "null", "none", "nan", "-", "--", "?", "unknown", "tbd", "not available", "missing", "nil",
           "#n/a", "<na>", "#ref!", "#value!", "#div/0!", "#name?", "#num!", "#null!", "0000-00-00", "n.a.", "not applicable"}
SAMPLE = 5000
ANY_DATE = date_format_list("mixed")
ID_NAME = re.compile(r"(^|_)(id|code|sku|ref|no|number|zip|postcode|pin)$|^(id|code)_")
PHONE_NAME = re.compile(r"phone|mobile|tel|contact|whatsapp|cell")
IDENTIFIER = re.compile(r"(^|_)(id|code|ref)$")  # 'contact_id' is not a phone number
DATE_NAME = re.compile(r"date|time|_at$|^dob|birth|created|updated")
NAME_NAME = re.compile(r"(^|_)(name|customer|client|contact_person|supplier|vendor|company)($|_)")
COUNTRY_NAME = re.compile(r"(^|_)(country|nation|country_code|country_name)($|_)")
URL_NAME = re.compile(r"url|website|web|site|link|homepage|linkedin")
POSTAL_NAME = re.compile(r"zip|postal|postcode|post_code")
STATE_NAME = re.compile(r"(^|_)(state|province|region|county)($|_)")
COMPANY_NAME = re.compile(r"company|organi[sz]ation|employer|business|firm|account_name")
JOB_NAME = re.compile(r"job|title|position|designation|role")
PERSON_NAME = re.compile(r"(^|_)(first_name|last_name|firstname|lastname|full_name|given_name|surname|family_name|fname|lname)($|_)")
PLACE_NAME = re.compile(r"city|district|division|area|country|state|region|thana|upazila")


def _ratio(count, total):
    return count / total if total else 0.0


def _shape(text):
    return re.sub(r"[A-Za-z]+", "a", re.sub(r"\d+", "9", text))


def _as_number(text):
    try:
        return float(read_number_text(text.translate(BANGLA_DIGITS).strip()))
    except ValueError:
        return None


# A unit is a separate word: "25 pcs". Letters stuck to digits (2B) are not a unit.
UNIT_NUMBER = re.compile(r"[+-]?\d[\d,]*(?:\.\d+)?\s+([A-Za-z]{1,8})\.?")


def _examples(rows, limit=3):
    return ", ".join(f"row {r}: {v!r}" for r, v in rows[:limit])


def profile_column(name, series, total_rows):
    """Describe one column: what it holds and what is wrong with it. Returns a dict."""
    key = normalize_header(name)
    texts = series.astype(str)
    stripped = texts.str.strip()
    empty = int((stripped == "").sum())
    lowered = stripped.str.lower()
    found_null = Counter(v for v in lowered if v in NULLISH and v != "")
    filled = [(row, v) for row, v in zip(series.index, stripped) if v and v.lower() not in NULLISH]
    values = [v for _, v in filled]
    sample = values if len(values) <= SAMPLE else values[:: max(1, len(values) // SAMPLE)]
    n = len(sample)
    info = {"column": name, "key": key, "rows": total_rows, "empty": empty, "null_words": dict(found_null),
            "filled": len(values), "unique": len(set(values)), "issues": [], "spec": {}, "kind": "text", "example": values[0] if values else "", "questions": []}
    issues, spec = info["issues"], info["spec"]

    def issue(text, rows=()):
        issues.append(text + (f" ({_examples(list(rows))})" if rows else ""))

    if not values:
        info["kind"] = "empty"
        issue("The column has no values at all")
        return info
    lead = [(r, v) for r, v in zip(series.index, texts) if v != v.strip() and v.strip()]
    if lead:
        issue(f"{len(lead)} value(s) have spaces at the start or end", [(r, v) for r, v in lead])
    odd = [(r, v) for r, v in zip(series.index, texts) if ODD.search(v)]
    if odd:
        info["odd"] = len(odd)
        issue(f"{len(odd)} value(s) hold hidden or look-alike characters (non-breaking space, zero-width, smart quotes, full-width letters)", odd)
    garbled = [(r, v) for r, v in zip(series.index, texts) if GARBLED.search(v)]
    if garbled:
        info["garbled"] = len(garbled)
        issue(f"{len(garbled)} value(s) look like text in the wrong encoding", garbled)
    if found_null:
        issue("Words that mean 'empty' are used: " + ", ".join(f"{w!r} x{c}" for w, c in found_null.most_common(6)))
    if empty:
        issue(f"{empty} empty value(s) ({_ratio(empty, total_rows):.1%})")

    emails = sum(1 for v in sample if re.match(EMAIL_PATTERN, v))
    bd = sum(1 for v in sample if BD_PHONE.fullmatch(bd_phone(v.translate(BANGLA_DIGITS))))
    intl = sum(1 for v in sample if re.fullmatch(r"\+?[\d\s()./-]{7,20}", v) and 7 <= len(re.sub(r"\D", "", v)) <= 15)
    dated = sum(1 for v in sample if standard_date(split_time(v.translate(BANGLA_DIGITS))[0], ANY_DATE) or excel_serial_to_date(v) != v)
    numbers = [x for x in (_as_number(v) for v in sample) if x is not None]
    pattern_ids = [re.fullmatch(r"([A-Za-z]{1,8}[-_/ ]?)(\d{2,})", v) for v in sample]
    id_hits = [m for m in pattern_ids if m]
    unique_ratio = _ratio(info["unique"], len(values))

    if _ratio(emails, n) >= 0.6:
        info["kind"] = "email"
        spec.update(type="email", case="lower", invalid="review")
        bad = [(r, v) for r, v in filled if not re.match(EMAIL_PATTERN, v)]
        if bad:
            issue(f"{len(bad)} value(s) are not valid emails", bad)
        if unique_ratio > 0.8:
            spec["duplicate"] = "review"
        roles = [(r, v) for r, v in filled if re.match(EMAIL_PATTERN, v) and is_role(v)]
        throwaway = [(r, v) for r, v in filled if re.match(EMAIL_PATTERN, v) and is_disposable(v)]
        if roles:
            spec["role_email"] = "flag"
            issue(f"{len(roles)} shared mailbox address(es) (info@, sales@ ...), not a person", roles)
        if throwaway:
            spec["disposable_email"] = "review"
            issue(f"{len(throwaway)} throw-away email address(es) (mailinator, yopmail ...)", throwaway)
    elif URL_NAME.search(key) and _ratio(sum(1 for v in sample if is_url(clean_url(v)) or is_url(clean_url(v), "domain")), n) >= 0.6:
        info["kind"] = "web address"
        spec.update(url="linkedin" if "linkedin" in key else "clean", invalid="flag")
        written = Counter(("www" if "www." in v.lower() else "") + ("http" if v.lower().startswith("http:") else "") +
                          ("slash" if v.endswith("/") else "") + ("utm" if "utm_" in v else "") for v in values)
        if len(written) > 1:
            issue(f"Web addresses are written in {len(written)} different ways (www, http, trailing slash, tracking parameters)")
    elif COUNTRY_NAME.search(key) and _ratio(sum(1 for v in sample if to_iso2(v)), n) >= 0.7:
        info["kind"] = "country"
        spec.update(country="iso2", invalid="review")
        info["only_bd"] = sum(1 for v in values if to_iso2(v) == "BD") >= 0.95 * len(values)
        styles = len(Counter(len(v) == 2 for v in values))
        wrong = [(r, v) for r, v in filled if not to_iso2(v)]
        if styles > 1 or len({v.casefold() for v in values}) > 0.5 * len(values) or any(len(v) > 3 for v in values):
            issue("Countries are written in different ways (names, codes, abbreviations)")
        if wrong:
            issue(f"{len(wrong)} value(s) are not a country", wrong)
    elif _ratio(bd, n) >= 0.5 and is_bd_international(values):
        info["kind"] = "phone (Bangladesh)"
        spec.update(phone="bd", invalid="review")
        shapes = Counter(_shape(v) for v in values)
        if len(shapes) > 1:
            issue(f"The phone numbers are written in {len(shapes)} different styles, e.g. " +
                  ", ".join(repr(next(v for v in values if _shape(v) == s)) for s, _ in shapes.most_common(3)))
        bad = [(r, v) for r, v in filled if not BD_PHONE.fullmatch(bd_phone(v.translate(BANGLA_DIGITS)))]
        if bad:
            issue(f"{len(bad)} value(s) are not valid Bangladeshi mobile numbers", bad)
    elif not IDENTIFIER.search(key) and ((PHONE_NAME.search(key) and _ratio(intl, n) >= 0.6) or (
            _ratio(bd, n) >= 0.5 and (PHONE_NAME.search(key) or any(v.startswith(("0", "+")) for v in sample)))):
        # Digits alone never say which country a number is from: a rule needs + prefixes or a country column.
        info["kind"] = "phone"
        info["international"] = _ratio(sum(1 for v in sample if v.startswith(("+", "00"))), n) >= 0.6
        info["all_plus"] = all(v.startswith(("+", "00")) for v in values)
        if info["international"]:
            spec.update(phone="intl", invalid="review")
        shapes = Counter(_shape(v) for v in values)
        if len(shapes) > 1:
            issue(f"The phone numbers are written in {len(shapes)} different styles, e.g. " +
                  ", ".join(repr(next(v for v in values if _shape(v) == sh)) for sh, _ in shapes.most_common(3)))
    elif _ratio(dated, n) >= 0.7 and not (not DATE_NAME.search(key) and all(re.fullmatch(r"\d+", v) for v in sample[:20])):
        info["kind"] = "date"
        spec.update(type="date", standardise=True, invalid="review")
        times = sum(1 for v in sample if split_time(v)[1] not in (None, (0, 0, 0)))
        if times >= 0.3 * n:
            spec["keep_time"] = True
        else:
            spec["strip_time"] = True
        if any(re.fullmatch(r"\d{5}(\.\d+)?", v) for v in sample):
            spec["excel_dates"] = True
            issue("Some dates are Excel serial numbers (e.g. 45672)")
        spec["date_order"] = "auto"
        # every value, not a sample: one month-first date among 100,000 rows matters
        numeric = [split_time(v.translate(BANGLA_DIGITS))[0] for v in values if NUMERIC_DATE.match(v)]
        if numeric:
            order, ambiguous, (day_first, month_first) = detect_date_order(numeric)
            if ambiguous and (order == "mixed" or not (day_first or month_first)):
                # Unsure: no numeric date is changed; the rows go to review.
                del spec["date_order"]
                spec["date_formats"] = ["%Y/%m/%d", *TEXT_FORMATS]
                info["questions"].append(
                    "is 03/04/2025 the 3rd of April or the 4th of March? The file does not say, so dates written with "
                    'numbers only are left unchanged and go to review. When the client has answered, replace '
                    '"date_formats" with "date_order": "dmy" (day first) or "mdy" (month first).')
            if order == "mixed":
                issue(f"Dates are written both day-first ({day_first}) and month-first ({month_first})")
            elif order == "mdy":
                issue(f"Dates look month-first (MM/DD/YYYY): {month_first} can only be read that way")
            elif not day_first:
                issue(f"{ambiguous} dates such as 03/04/2025 could be day-first or month-first; nothing in the file decides")
        shapes = Counter(_shape(v) for v in values)
        if len(shapes) > 1:
            issue(f"Dates are written in {len(shapes)} different styles, e.g. " +
                  ", ".join(repr(next(v for v in values if _shape(v) == s)) for s, _ in shapes.most_common(3)))
        failed = [(r, v) for r, v in filled if not (standard_date(split_time(v.translate(BANGLA_DIGITS))[0], ANY_DATE) or excel_serial_to_date(v) != v)]
        if failed:
            issue(f"{len(failed)} value(s) are not dates this program can read", failed)
        good = [standard_date(split_time(v.translate(BANGLA_DIGITS))[0], ANY_DATE) for _, v in filled]
        good = [g for g in good if g]
        if good:
            info["range"] = f"{min(good)} to {max(good)}"
            if max(good) > date.today().isoformat():
                issue(f"{sum(1 for g in good if g > date.today().isoformat())} date(s) are in the future")
            if min(good) < "1990-01-01":
                issue(f"{sum(1 for g in good if g < '1990-01-01')} date(s) are before 1990")
    elif (numbers and not never_a_number(name) and not ID_NAME.search(key) and sum(map(plain_number, values)) >= 0.95 * len(values)
          and not any(re.fullmatch(r"0\d+", v) for v in values)):
        numbers = [_as_number(v) for v in sample if plain_number(v)]
        whole = all(x == int(x) for x in numbers)
        info["kind"] = "whole number" if whole else "number"
        spec.update(type="whole_number" if whole else "number", invalid="review")
        raw = [(r, v) for r, v in filled if _as_number(v) is None]
        units = sorted({m.group(1).lower() for _, v in raw for m in [UNIT_NUMBER.fullmatch(v)] if m} - {"k", "m", "mn", "mm", "b", "bn"})
        if units:
            spec["units"] = units
            issue(f"Numbers carry unit words: {units}")
        written = [(r, v) for r, v in raw if not UNIT_NUMBER.fullmatch(v) and number_from_words(v.lower()) != v.lower()]
        if written:
            spec["words"] = True
            issue(f"{len(written)} number(s) are written in words", written)
        raw = [(r, v) for r, v in raw if not UNIT_NUMBER.fullmatch(v) and (r, v) not in written]
        if raw:
            issue(f"{len(raw)} value(s) are not numbers", raw)
        formatted = [v for v in sample if _as_number(v) is not None and not re.fullmatch(r"[+-]?\d+(\.\d+)?", v)]
        if formatted:
            issue(f"{len(formatted)} number(s) carry commas, currency signs or Bangla digits, e.g. {formatted[0]!r}")
        negative = [(r, v) for r, v in filled if (_as_number(v) or 0) < 0]
        if negative:
            if negative_is_wrong(name, len(negative), len(filled)):
                spec["negative"] = "review"
            issue(f"{len(negative)} negative value(s)", negative)
        if len(numbers) > 20:
            middle = statistics.median(numbers)
            spread = statistics.median(abs(x - middle) for x in numbers) or (abs(middle) * 0.1) or 1
            extreme = [(r, v) for r, v in filled if (_as_number(v) is not None and abs(_as_number(v) - middle) > 50 * spread)]
            if extreme:
                issue(f"{len(extreme)} value(s) are extremely far from the rest (median {middle:g})", extreme)
        info["range"] = f"{min(numbers):g} to {max(numbers):g}"
        if any("." in v for v in sample) and whole is False and all(x == int(x) for x in numbers):
            spec["integer_if_whole"] = True
    elif not is_address_part(name) and _ratio(len(id_hits), n) >= 0.8 and len({re.sub(r"[^A-Za-z]", "", m.group(1)).upper() for m in id_hits}) <= 1 and (ID_NAME.search(key) or (unique_ratio > 0.5 and all(" " not in m.group(1) and len(m.group(1).strip("-_/")) <= 4 for m in id_hits))):
        letters = Counter(re.sub(r"[^A-Za-z]", "", m.group(1)).upper() for m in id_hits).most_common(1)[0][0]
        separator = Counter(m.group(1)[-1] if m.group(1)[-1] in "-_/" else "" for m in id_hits).most_common(1)[0][0]
        prefix = letters + separator
        digits = Counter(len(m.group(2)) for m in id_hits).most_common(1)[0][0]
        info["kind"] = "id"
        spec.update(id_format={"prefix": prefix, "digits": digits}, invalid="review")
        if unique_ratio > 0.8:
            spec["duplicate"] = "review"
        styles = Counter(_shape(v) for v in values)
        if len(styles) > 1:
            issue(f"IDs are written in {len(styles)} styles, e.g. " + ", ".join(repr(next(v for v in values if _shape(v) == s)) for s, _ in styles.most_common(3)))
    else:
        info["kind"] = "text"
        if not never_a_number(name) and 0.6 * len(values) <= sum(map(plain_number, values)) < 0.95 * len(values):
            info["questions"].append("most values are numbers but not all. Is it a number column? No number rule was suggested.")
        if ID_NAME.search(key) and unique_ratio > 0.8:
            info["kind"] = "id (text)"
            spec["duplicate"] = "review"
        letters = [v for v in sample if any(c.isalpha() for c in v)]
        if POSTAL_NAME.search(key) and not letters or POSTAL_NAME.search(key) and _ratio(len(letters), n) < 0.5:
            info["kind"] = "postal code"
            spec["postal_code"] = True
            spec.pop("duplicate", None)
        elif STATE_NAME.search(key) and _ratio(sum(1 for v in sample if any(is_state(format_state(v, 'abbr', c), c) for c in ('US', 'CA', 'AU'))), n) >= 0.6:
            info["kind"] = "state / province"
            spec["state"] = "abbr"
        elif is_company_column(name, values) and not PERSON_NAME.search(key) and letters:
            info["kind"] = "company"
            spec.update(company=True, company_group=len(values) >= 50 and bool(consolidate(dict(enumerate(values)))))
        elif JOB_NAME.search(key) and letters and info["unique"] <= 0.6 * len(values) + 10:
            info["kind"] = "job title"
            spec["case"] = "job_title"
        elif PERSON_NAME.search(key) and letters:
            info["kind"] = "person name"
            spec.update(case="name", strip_titles=True)
        if info["kind"] != "text":
            letters = []
        if letters:
            styles = Counter("lower" if v == v.lower() else "UPPER" if v == v.upper() else "Title" if v == v.title() else "mixed"
                             for v in letters)
            ascii_styles = {k: c for k, c in styles.items() if k != "mixed"}
            if len([c for c in ascii_styles.values() if c >= 0.05 * len(letters)]) > 1:
                issue("Capital letters are used in different ways: " + ", ".join(f"{k} x{c}" for k, c in styles.most_common(3)))
            if is_person_contact(name) and one_case(letters):
                spec["case"] = "name"
            elif (NAME_NAME.search(key) or PLACE_NAME.search(key)) and one_case(letters):
                info["questions"].append("written all in capitals or all in small letters. Should the capitals be changed? "
                                         "No rule was suggested.")
        if info["kind"] == "text" and COMPANY_NAME.search(key) and not is_company_column(name, values) and not says_not_a_name(name):
            info["questions"].append('does it hold company names? Only then add "company": true.')
        limit = max(30, int(0.05 * total_rows))
        if info["kind"] == "text" and info["unique"] <= limit and info["unique"] <= 0.5 * len(values) and len(values) >= 30 and not ID_NAME.search(key):
            info["kind"] = "category"
            advice = canonical_advice(name, values)
            if advice == "yes":
                spec["canonical"] = "auto"
            elif advice == "ask":
                info["questions"].append('some values differ only in capitals or spaces, but "canonical": "auto" would also change '
                                         "spelling or punctuation here. Add it only if that is wanted.")
            top = Counter(v.casefold() for v in values)
            variants = {}
            for v in values:
                variants.setdefault(v.casefold(), set()).add(v)
            spelled = [k for k, s in variants.items() if len(s) > 1]
            if spelled:
                issue(f"{len(spelled)} value(s) are written with different capital letters, e.g. " + " / ".join(sorted(variants[spelled[0]])))
            info["top"] = ", ".join(f"{v} ({c})" for v, c in top.most_common(5))
        if len(values) >= 5 and statistics.mean(len(v) for v in values) > 60:
            info["kind"] = "free text"
            spec.pop("case", None)
            spec.pop("canonical", None)

    if POSTAL_NAME.search(key):
        spec.pop("duplicate", None)  # many people and businesses share one postal code
    if empty == 0 and not found_null:
        spec["missing"] = "review"
    elif empty + sum(found_null.values()) <= 0.2 * total_rows and info["kind"] != "free text":
        spec["missing"] = "flag"
    info["spec"] = spec
    return info


def read_for_profile(paths, sheet, options):
    """Read the file(s) for --profile. When the first line cannot be the header, try "auto".
    Notes about skipped title lines keep the line numbers only, never the contents."""
    try:
        df = read_and_stack(paths, sheet, options)
    except CleanerError as first_error:
        if options.get("header_row"):  # the person chose the header row: do not change it
            raise
        try:
            df = read_and_stack(paths, sheet, {**options, "header_row": "auto"})
        except CleanerError:
            raise first_error
        if not any("above the header" in note for note in df.attrs.get("notes", [])):
            raise first_error
    df.attrs["notes"] = [note.split("):")[0] + ")." if note.startswith("Skipped ") and "above the header" in note
                         else note for note in df.attrs.get("notes", [])]
    return df


def profile_table(df):
    """The profile of a whole table: columns, duplicate rows, notes."""
    columns = [profile_column(c, df[c], len(df)) for c in df.columns if not str(c).startswith("_")]
    texts = df[[c for c in df.columns if not str(c).startswith("_")]].astype(str).apply(lambda col: col.str.strip().str.casefold())
    same = texts.duplicated(keep=False)
    result = {"rows": len(df), "columns": columns, "duplicate_rows": int(texts.duplicated().sum()),
              "duplicate_row_numbers": [int(i) for i in df.index[same][:10]],
              "notes": list(df.attrs.get("notes", [])),
              "phone_country": phone_country(df, NULLISH)}
    return result


def suggest_settings(profile, df=None):
    """A settings dictionary that fits the data. A starting point, to be checked with the client."""
    settings = {"columns": {}}
    found = {w for c in profile["columns"] for w in c["null_words"]}
    extra = found - set(DEFAULT_NULL_WORDS)
    for column in profile["columns"]:
        if column["kind"] == "empty":
            settings["columns"][column["key"]] = {"required_column": False}
            continue
        settings["columns"][column["key"]] = dict(column["spec"])
    country = next((c["key"] for c in profile["columns"] if c["kind"] == "country"), None)
    hint = profile.get("phone_country")
    for column in profile["columns"]:
        spec = settings["columns"].get(column["key"], {})
        if column["kind"] == "phone" and not country:
            if hint:
                spec.update(phone="intl", default_country=hint[0], invalid="review")
            elif "phone" not in spec:  # no evidence of a country: only separators are removed
                spec.update(phone=True, invalid="flag")
        if column["kind"] == "phone" and country:
            only_bd = next(c for c in profile["columns"] if c["key"] == country).get("only_bd")
            spec.update({"phone": "bd"} if only_bd else {"phone": "intl", "country_column": country}, invalid="review")
        if column["kind"] in ("postal code", "state / province") and country:
            spec["country_column"] = country
        elif column["kind"] == "postal code":
            spec.pop("postal_code", None)  # postal codes differ by country: no country column, no rule
    # "NA", "Nil" or "unknown" can be a surname, a country code (Namibia) or an answer in a text column.
    # They mean "empty" only where the column cannot hold such a word.
    for column in profile["columns"]:
        spec = settings["columns"].get(column["key"], {})
        words = sorted(extra & set(column["null_words"]))
        if words and any(k in spec for k in ("type", "phone", "postal_code", "id_format", "url")):
            spec["null_words"] = words
    if any(c.get("odd") or c.get("garbled") for c in profile["columns"]):
        settings["unicode_cleanup"] = True
    read = {}
    if any("Skipped" in note and "above the header" in note for note in profile["notes"]):
        read["header_row"] = "auto"
    if any("garbled" in note for note in profile["notes"]):
        read["fix_mojibake"] = True
    if read:
        settings["read"] = read
    names = [c for c in profile["columns"] if (NAME_NAME.search(c["key"]) or c["key"] == "nom") and c["kind"] == "text"]
    contacts = [c["key"] for c in profile["columns"] if c["kind"] in ("email", "phone (Bangladesh)", "phone")]
    first = next((c["key"] for c in profile["columns"] if re.search(r"first|given|fname", c["key"]) and c["kind"] == "person name"), None)
    last = next((c["key"] for c in profile["columns"] if re.search(r"last|sur|family|lname", c["key"]) and c["kind"] == "person name"), None)
    if first and last and contacts and "full_name" not in settings["columns"]:
        settings["columns"]["full_name"] = {}
        settings["derive"] = [{"type": "concat", "column": "full_name", "from": [first, last], "separator": " "}]
        settings["duplicate_groups"] = [{"columns": ["full_name"], "similar": 0.85, "same_any": contacts, "action": "review"}]
    elif contacts and (names := names or [c for c in profile["columns"] if c["kind"] == "company"]):
        # Same name written a little differently AND the same phone or email: very few false alarms
        settings["duplicate_groups"] = [{"columns": [names[0]["key"]], "similar": 0.85, "same_any": contacts,
                                         "action": "review"}]
    return settings


def profile_report(profile, settings):
    out = ["# Data profile", "", f"{profile['rows']:,} rows, {len(profile['columns'])} columns.", ""]
    for note in profile["notes"]:
        out.append(f"- Note: {note}")
    if profile["duplicate_rows"]:
        out.append(f"- {profile['duplicate_rows']} row(s) are complete copies of an earlier row (rows like {profile['duplicate_row_numbers'][:5]}).")
    out += ["", "## Columns", "", "| Column | Looks like | Empty | Different values | Problems found |", "|---|---|---|---|---|"]
    for c in profile["columns"]:
        out.append(f"| {c['column']} | {c['kind']} | {c['empty']} | {c['unique']} | {len(c['issues'])} |")
    out += ["", "## Problems found, column by column", ""]
    for c in profile["columns"]:
        if c["issues"]:
            out.append(f"### {c['column']}")
            out += [f"- {i}" for i in c["issues"]]
            out.append("")
    out += ["## Please confirm", ""]
    out += [f"- {line}" for line in questions(profile, settings)] or ["- Nothing to confirm."]
    out += ["", "## How to use the suggested settings", "",
            "`suggested_settings.json` is a first draft made from this file only. Check it with the client:",
            "copy it to `clients/<name>.json`, run `python clean_csv.py <file> --client <name>`, and look at the review file.",
            "Rules that reject or review rows (missing, invalid, duplicate) are guesses about what matters; change them to fit the client's rules.", ""]
    return "\n".join(out)


def write_profile(df, input_file, output_folder="output"):
    """Write profile.md, profile.xlsx and suggested_settings.json in a new folder. Returns the folder."""
    from pathlib import Path
    from cleaner.settings.validate import check_settings
    profile = profile_table(df)
    settings = suggest_settings(profile, df)
    check_settings(settings)
    folder = new_run_folder(output_folder, Path(input_file).stem + "_profile")
    (folder / "suggested_settings.json").write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (folder / "profile.md").write_text(profile_report(profile, settings), encoding="utf-8")
    columns = pd.DataFrame([{"column": c["column"], "looks_like": c["kind"], "rows": c["rows"], "empty": c["empty"],
                             "filled": c["filled"], "different_values": c["unique"], "range": c.get("range", ""),
                             "most_common": c.get("top", ""), "example": c["example"], "problems": len(c["issues"])}
                            for c in profile["columns"]])
    issues = pd.DataFrame([{"column": c["column"], "problem": i} for c in profile["columns"] for i in c["issues"]],
                          columns=["column", "problem"])
    flat = pd.DataFrame([{"column": k, "setting": s, "value": json.dumps(v, ensure_ascii=False)}
                         for k, spec in settings["columns"].items() for s, v in spec.items()],
                        columns=["column", "setting", "value"])
    write_excel_report(folder / "profile.xlsx", {"Columns": columns, "Problems": issues, "Suggested settings": flat}, None)
    return folder
