"""Merging rows that are the same person or company into one record (duplicate_groups with "action": "merge")."""

import re
from collections import defaultdict

import pandas as pd

try:
    import phonenumbers
except ImportError:  # the package is listed in requirements.txt
    phonenumbers = None

from cleaner.checks.fuzzy import similar_groups
from cleaner.checks.validate import comparison_key
from cleaner.consent_terms import (BLOCKED, CONSENTED, NOT_BLOCKED, REFUSED, column_kind,
                                   value_key)
from cleaner.rules.changes import merge_changes
from cleaner.constants import EMAIL_PATTERN
from cleaner.rules.column_rules import header_words
from cleaner.rules.email_kinds import is_role
from cleaner.rules.geo import to_iso2
from cleaner.rules.names import is_nickname_match
from cleaner.rules.phone import PHONE_LIST_SEP
from cleaner.rules.unicode import words_only

MERGED_FROM = "_merged_from"
OTHER_EMAILS = "other_emails"
TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "sir", "md", "mx"}
PHONE_COL_RE = re.compile(r"(^|_)(phone|mobile|tel|telephone|whatsapp|cell|phone_number|contact_number)($|_)", re.I)
COMPANY_COL_RE = re.compile(r"(^|_)(company|org|organization|organisation|employer|business|firm|account_name|company_name)($|_)", re.I)
EMAIL_COL_RE = re.compile(r"(^|_)(e?mail|work_email|contact_email|email_address)($|_)", re.I)
# Words in a column header that show it holds a person's or a company's name.
NAME_ENDS = {"name", "surname", "fullname", "firstname", "lastname"}
PARTY_HEADERS = {"company", "organisation", "organization", "org", "business", "employer", "firm", "dba", "raison_sociale",
                 "contact", "customer", "client", "owner", "licensee", "applicant", "provider", "vendor", "supplier",
                 "member", "patient", "person"}
NOT_A_PARTY = {"user", "product", "item", "file", "domain", "sku", "category", "brand", "model", "plan", "campaign",
               "city", "country", "state", "street", "district", "region", "county", "town"}


def _is_name_col(col, spec):
    if spec.get("type") not in (None, "text") or spec.get("phone"):
        return False
    if spec.get("company") or spec.get("company_group") or spec.get("strip_titles") or spec.get("case") == "name":
        return True
    header = re.sub(r"(_\d+)+$|(?<=name)\d+$", "", header_words(col))  # 'Business Name 2', 'name1'
    words = header.split("_")
    if NOT_A_PARTY & set(words):
        return False
    return (header in PARTY_HEADERS or words[-1] in NAME_ENDS or words[0] in ("nom", "prenom")
            or words[:2] == ["name", "of"])


def _is_phone_col(col, spec):
    return bool(spec.get("phone")) or bool(PHONE_COL_RE.search(str(col)))


def _is_company_col(col, spec):
    return bool(spec.get("company") or spec.get("company_group")) or bool(COMPANY_COL_RE.search(str(col)))


def _is_email_col(col, spec):
    return spec.get("type") == "email" or bool(EMAIL_COL_RE.search(str(col)))


def _is_shared_mailbox(value):
    text = str(value).strip()
    return bool(text and "@" in text and is_role(text))


def _email_key(text):
    return str(text).strip().casefold()


def _exact_name_key(text):
    """Ignore capitals, punctuation and titles, but keep single-letter initials (J. Smith != M. Smith)."""
    words = [w for w in words_only(str(text).casefold()).split() if w not in TITLES]
    return " ".join(words)


def _full_name(data, i):
    """The person's name of a row, from a full name column or first + last name."""
    for col in ("full_name", "name", "contact_name"):
        if col in data and str(data[col][i]).strip():
            return str(data[col][i])
    return " ".join(str(data[c][i]) for c in ("first_name", "last_name") if c in data)


def _given_names_differ(a, b):
    """John Smith / Joan Smith: the first word differs. Word order and initials alone do not count."""
    left, right = _norm(a).split(), _norm(b).split()
    return bool(left and right) and sorted(left) != sorted(right) and left[0] != right[0]


def _weak_match_only(group, present):
    """True if every match column is phone and/or company."""
    cols = group.get("columns", [])
    return bool(cols) and all(_is_phone_col(c, present.get(c, {})) or _is_company_col(c, present.get(c, {})) for c in cols)


def _shared_non_role_email(rows, data, order, email_cols):
    """True if all rows share at least one identical non-shared-mailbox email."""
    for col in email_cols:
        if col not in data:
            continue
        keys = {_email_key(data[col][order[r]]) for r in rows}
        if len(keys) == 1:
            only = next(iter(keys))
            if only and not _is_shared_mailbox(only):
                return True
    return False


def _clusters(df, group, present, email_cols):
    cols = group["columns"]
    if group.get("similar"):
        found, _ = similar_groups(df, cols, group.get("same", []), float(group["similar"]),
                                  lambda series: comparison_key(series, "ignore_case"),
                                  group.get("ignore_words", []), group.get("same_any", []),
                                  skip_role_emails=True, email_columns=email_cols)
        return found
    keys = pd.DataFrame({c: comparison_key(df[c], present[c].get("compare", "ignore_case")) for c in cols}, index=df.index)
    keys = keys[(keys != "").all(axis=1)]
    same = defaultdict(list)
    for row, key in zip(keys.index, keys.itertuples(index=False, name=None)):
        same[key].append(row)
    return [rows for rows in same.values() if len(rows) > 1]


def _is_initial(word):
    return len(word) == 1 and word.isascii() and word.isalpha()


def _norm(text):
    """Values that differ only by capitals, punctuation, a middle initial or a title count as the same.
    One character of another script (王, ক) is a whole word, not an initial."""
    words = words_only(text.casefold()).split()
    return " ".join(w for w in words if w not in TITLES and (not _is_initial(w) or len(words) == 1))


def _differs(mine, theirs):
    """An initial on one side only is harmless; J / M Smith or A / B Street are not the same."""
    initials = [[w for w in words_only(t.casefold()).split() if _is_initial(w)] for t in (mine, theirs)]
    return _norm(mine) != _norm(theirs) or bool(all(initials) and initials[0] != initials[1])


def _merge_wins_mode(column, settings):
    """Return 'yes', 'no' or 'off' for a column (explicit setting or name default).
    A name like "no consent" gives 'ask': no value wins, rows that differ go to review."""
    spec = settings.get("columns", {}).get(column, {})
    if spec.get("merge_wins") is not None:
        return spec["merge_wins"]
    kinds = {column_kind(name) for name in (column, *spec.get("aliases", []))}
    return "yes" if "block" in kinds else "ask" if "unsure" in kinds else "no" if "consent" in kinds else "off"


def permission_columns(settings):
    """Columns that the settings (name, alias or "merge_wins") mark as saying who may be mailed."""
    return {c for c in settings.get("columns", {}) if _merge_wins_mode(c, settings) != "off"}


def _classify_flag(value, mode):
    """Return 'win', 'lose', 'empty' or 'unclear' for a value in a merge_wins column."""
    cleaned = value_key(value)
    if cleaned == "":
        return "empty"
    if mode == "ask":
        return "unclear"
    if mode == "yes":
        return "win" if cleaned in BLOCKED else "lose" if cleaned in NOT_BLOCKED else "unclear"
    return "win" if cleaned in REFUSED else "lose" if cleaned in CONSENTED else "unclear"


def _unsafe_reason(rows, data, order, group, present, email_cols):
    """Return a plain reason if a cluster must go to review instead of merging automatically."""
    cols = group["columns"]
    if _weak_match_only(group, present):
        return f"Not merged automatically: matching only on phone/company ({' + '.join(cols)}) is unsafe."
    for col in cols:
        if col in email_cols and any(_is_shared_mailbox(data[col][order[r]]) for r in rows):
            return f"Not merged automatically: shared mailbox address in {col} cannot be used to merge records."
    matched = cols + group.get("same", [])
    if (not group.get("same_any") and all(_is_name_col(c, present.get(c, {})) for c in matched)
            and any(len({data[c][order[r]] for r in rows}) > 1 for c in data if not c.startswith("_"))):
        return (f"Not merged automatically: the rule matches only a name ({' + '.join(cols)}) "
                "and the rows differ. They may be different people or companies.")
    names = [_exact_name_key(_full_name(data, order[r])) for r in rows]
    if any(is_nickname_match(a, b) for i, a in enumerate(names) for b in names[i + 1:]):
        return "Not merged automatically: nickname match requires human review."
    if group.get("similar"):
        exact_names = all(len({_exact_name_key(data[c][order[r]]) for r in rows}) == 1
                          and bool(_exact_name_key(data[c][order[rows[0]]])) for c in cols)
        if not exact_names and not _shared_non_role_email(rows, data, order, email_cols):
            return "Not merged automatically: similar names without identical name or non-shared-mailbox email."
        for c in cols:
            if c in email_cols or _is_company_col(c, present.get(c, {})):
                continue
            values = [str(data[c][order[r]]) for r in rows]
            if any(_given_names_differ(a, b) for i, a in enumerate(values) for b in values[i + 1:]):
                return "Not merged automatically: the first names differ. They may be two people sharing an address."
    return ""


def _addresses(data, i, columns, email_cols, flags):
    """Every email address of one row: any filled email column, or an address in any other column."""
    found = set()
    for column in columns:
        text = str(data[column][i]).strip()
        if column in email_cols and column not in flags:
            found.update(p.casefold() for p in re.split(r"[;,|/\s]+", text) if p)
        elif "@" in text:
            parts = [p for p in re.split(r"[;,|\s]+", text) if p]
            if all(re.match(EMAIL_PATTERN, p) for p in parts):
                found.update(p.casefold() for p in parts)
    return frozenset(found)


def _different_emails(rows, data, order, columns, email_cols, flags):
    return len({_addresses(data, order[r], columns, email_cols, flags) for r in rows} - {frozenset()}) > 1


def _email_reason(rows):
    shown = ", ".join(map(str, rows[:10]))
    return (f"Not merged automatically: rows {shown} are linked but have different email addresses. "
            "They may be different people.")


def _linked(clusters):
    """Join clusters that share a row, so that chains (A-B, B-C) become one set."""
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for rows in clusters:
        for row in rows[1:]:
            parent[find(row)] = find(rows[0])
    joined = defaultdict(list)
    for row in list(parent):
        joined[find(row)].append(row)
    return list(joined.values())


def merge_duplicate_rows(cleaned, original, changes, settings, _apart=frozenset()):
    """Returns (cleaned, changes, merged_away, conflicts).
    merged_away: {row: reason} for rows folded into another (they go to the rejected file).
    conflicts: {row: reason} for rows that need human review."""
    groups = [g for g in settings.get("duplicate_groups", []) if g.get("action") == "merge"]
    present = {c: s for c, s in settings["columns"].items() if c in cleaned.columns}
    groups = [g for g in groups if all(c in present for c in g["columns"] + g.get("same", []) + g.get("same_any", []))]
    if not groups:
        return cleaned, changes, {}, {}
    given = cleaned
    cleaned = cleaned.copy()
    cleaned[MERGED_FROM] = ""
    data_columns = [c for c in cleaned.columns if not c.startswith("_")]
    email_cols = {c for c in data_columns if _is_email_col(c, present.get(c, {}))}
    win_modes = {c: _merge_wins_mode(c, settings) for c in data_columns}
    order = {row: i for i, row in enumerate(cleaned.index)}
    data = {c: cleaned[c].to_numpy(dtype=object, copy=True) for c in [*data_columns, MERGED_FROM]}
    merged_away, conflicts, updates, touched_all = {}, {}, [], set()
    flags = {c for c, mode in win_modes.items() if mode != "off"}

    def differ(rows):
        return _different_emails(rows, data, order, data_columns, email_cols, flags)

    # Chains across rules: rows linked by any rule with two different emails are kept apart, all of them.
    apart, late = set(_apart), set()
    if len(groups) > 1:
        links = [rows for group in groups if not _weak_match_only(group, present)
                 for rows in _clusters(cleaned, group, present, email_cols)]
        for rows in _linked(links):
            if differ(rows):
                apart.update(rows)
    for r in sorted(apart, key=order.get):
        conflicts[r] = "Not merged automatically: linked to rows with a different email address."
    family = {}  # survivor -> every row folded into it
    for group in groups:
        active = cleaned.drop(index=list(merged_away))
        match_columns = (set(group["columns"]) | set(group.get("same", [])) | set(group.get("same_any", []))
                         | set(group.get("ignore_columns", [])))
        match_columns |= {c for c in data_columns if c == "id" or c.endswith("_id")}
        touched = {MERGED_FROM}
        for rows in _clusters(active, group, present, email_cols):
            rows = sorted(rows, key=order.get)
            stop_why = _unsafe_reason(rows, data, order, group, present, email_cols)
            if apart.intersection(rows):
                stop_why = stop_why or _email_reason(rows)
            elif not _weak_match_only(group, present) and differ(rows):
                stop_why = stop_why or _email_reason(rows)
                if any(r in family for r in rows):  # an earlier merge joined a row that is now in doubt
                    late.update(x for r in rows for x in [r, *family.get(r, [])])
            if stop_why:
                for r in rows:
                    if stop_why not in conflicts.get(r, ""):
                        conflicts[r] = f"{conflicts[r]}; {stop_why}" if r in conflicts else stop_why
                continue
            filled = {r: sum(1 for c in data_columns if data[c][order[r]] != "") for r in rows}
            how = group.get("survivor", "most_complete")
            survivor = (rows[0] if how == "first" else rows[-1] if how == "last"
                        else max(rows, key=lambda r: (filled[r], -order[r])))
            others = sorted((r for r in rows if r != survivor), key=lambda r: (-filled[r], order[r]))
            clash, unclear = [], []
            own_emails = {_email_key(data[c][order[survivor]]) for c in email_cols} - {""}
            for column in data_columns:
                mode = win_modes[column]
                mine = data[column][order[survivor]]
                if mode == "ask":  # direction unknown: show every difference, pick no winner
                    said = {value_key(data[column][order[r]]): data[column][order[r]] for r in rows}
                    said.pop("", None)
                    if len(said) > 1:
                        shown = " vs ".join(f"'{v}'" for v in said.values())
                        unclear.append(f"{column}: {shown} (check what this column means)")
                elif mode != "off":
                    mine_kind = _classify_flag(mine, mode)
                    if mine_kind == "unclear":
                        unclear.append(f"{column}: unclear value '{mine}' (row {survivor})")
                    winner_val, winner_row = (mine, survivor) if mine_kind == "win" else (None, None)
                    for other in others:
                        theirs = data[column][order[other]]
                        if theirs.strip() == "":
                            continue
                        their_kind = _classify_flag(theirs, mode)
                        if their_kind == "unclear":
                            unclear.append(f"{column}: unclear value '{theirs}' (row {other})")
                        if their_kind == "win" and winner_val is None:
                            winner_val, winner_row = theirs, other
                    if winner_val is not None:
                        if mine_kind != "win":
                            data[column][order[survivor]] = winner_val
                            touched.add(column)
                            updates.append((survivor, column, winner_val,
                                            f"kept from the duplicate on row {winner_row}: {column} must not be lost"))
                        continue
                for other in others:
                    theirs = data[column][order[other]]
                    if theirs == "":
                        continue
                    if mine == "":
                        their_emails = {_email_key(data[c][order[other]]) for c in email_cols} - {""}
                        if (mode in ("yes", "no") and _classify_flag(theirs, mode) == "lose"
                                and own_emails and their_emails and not own_emails & their_emails):
                            # permission belongs to the address that gave it
                            unclear.append(f"{column}: empty, but '{theirs}' for another email address (row {other})")
                            continue
                        data[column][order[survivor]] = mine = theirs
                        touched.add(column)
                        updates.append((survivor, column, theirs, f"filled from the duplicate on row {other}"))
                    elif column in email_cols:
                        if _email_key(mine) != _email_key(theirs):
                            if OTHER_EMAILS not in data:
                                data[OTHER_EMAILS] = cleaned[OTHER_EMAILS].to_numpy(dtype=object, copy=True) if OTHER_EMAILS in cleaned.columns else pd.Series("", index=cleaned.index, dtype=object).to_numpy(dtype=object, copy=True)
                            existing = [e.strip() for e in str(data[OTHER_EMAILS][order[survivor]]).split(";") if e.strip()]
                            seen_keys = {_email_key(mine)} | {_email_key(e) for e in existing}
                            if _email_key(theirs) not in seen_keys:
                                existing.append(theirs.strip())
                                combined = "; ".join(existing)
                                data[OTHER_EMAILS][order[survivor]] = combined
                                touched.add(OTHER_EMAILS)
                                updates.append((survivor, OTHER_EMAILS, combined, f"extra email kept from the duplicate on row {other}"))
                    elif _differs(mine, theirs) and column not in match_columns:
                        if mode == "off" or (_classify_flag(mine, mode) != "unclear"
                                             and _classify_flag(theirs, mode) != "unclear"):
                            clash.append(f"{column}: '{mine}' vs '{theirs}' (row {other})")
            if OTHER_EMAILS in data:  # extra emails kept earlier move along with their row
                have = [e.strip() for r in [survivor, *others] for e in str(data[OTHER_EMAILS][order[r]]).split(";")]
                main = {_email_key(data[c][order[survivor]]) for c in email_cols}
                extra = list({_email_key(e): e for e in have if e and _email_key(e) not in main}.values())
                if "; ".join(extra) != data[OTHER_EMAILS][order[survivor]]:
                    data[OTHER_EMAILS][order[survivor]] = "; ".join(extra)
                    touched.add(OTHER_EMAILS)
                    updates.append((survivor, OTHER_EMAILS, "; ".join(extra), "extra email kept from an earlier merge"))
            family[survivor] = family.get(survivor, []) + [x for o in others for x in [o, *family.get(o, [])]]
            label = ", ".join(map(str, others))
            earlier = [conflicts.pop(r) for r in [survivor, *others] if r in conflicts]
            merged = data[MERGED_FROM]
            merged[order[survivor]] = (merged[order[survivor]] + ", " if merged[order[survivor]] else "") + label
            for other in others:
                merged_away[other] = f"Merged into row {survivor} (same {' + '.join(group['columns'])})"
                if merged[order[other]]:
                    merged[order[survivor]] += ", " + merged[order[other]]
            if unclear or (clash and group.get("on_conflict", "review") == "review"):
                shown = unclear + clash if group.get("on_conflict", "review") == "review" else unclear
                earlier.append(f"Merged rows {label}; the values differ: " + "; ".join(shown[:4]))
            if earlier:
                conflicts[survivor] = "; ".join(earlier)
        for column in touched:
            cleaned[column] = data[column]
        touched_all |= touched
    if late - apart:  # start again without merging those rows
        return merge_duplicate_rows(given, original, changes, settings, frozenset(apart | late))
    log_orig = original.assign(**{OTHER_EMAILS: ""}) if (OTHER_EMAILS in touched_all and OTHER_EMAILS not in original.columns) else original
    return cleaned, merge_changes(changes, updates, log_orig), merged_away, conflicts


def review_lost_refusals(table, rejects, reviews, settings):
    """A row rejected as a duplicate may hold a refusal that the first row lacks: a person must look."""
    modes = {c: _merge_wins_mode(c, settings) for c in table.columns if not c.startswith("_")}
    for row, reasons in list(rejects.items()):
        for first in {int(n) for r in reasons for n in re.findall(r"uplicate.*, first seen on row (\d+)", r)}:
            for column, mode in modes.items():
                if mode == "off":
                    continue
                theirs, mine = table.at[row, column], table.at[first, column]
                if (_classify_flag(theirs, mode) in ("win", "unclear") and _classify_flag(mine, mode) != "win"
                        and theirs.strip().casefold() != mine.strip().casefold()):
                    reviews[first].append(f"The rejected duplicate on row {row} has a different {column} - "
                                          "it may be a refusal")


def review_refused_addresses(table, rejects, reviews, settings):
    """A refusal belongs to the email address: any other row that would mail the same address needs a person."""
    columns = [c for c in table.columns if not c.startswith("_")]
    emails = [c for c in columns if c == OTHER_EMAILS or _is_email_col(c, settings["columns"].get(c, {}))]
    modes = {c: m for c in columns if (m := _merge_wins_mode(c, settings)) != "off"}
    if not emails or not modes:
        return
    addresses = defaultdict(set)
    for column in emails:
        for row, value in table[column].items():
            addresses[row].update(_email_key(part) for part in str(value).split(";") if part.strip())
    for column, mode in modes.items():
        values = table[column].to_dict()
        kinds = {row: _classify_flag(value, mode) for row, value in values.items()}
        refused = defaultdict(dict)  # address -> {what a row says (no, or unclear): the first such row}
        for row, kind in kinds.items():
            if kind in ("win", "unclear"):
                for address in addresses[row]:
                    refused[address].setdefault(value_key(values[row]), row)
        for row in table.index:
            if row in rejects or kinds[row] == "win" or any("may be a refusal" in why for why in reviews.get(row, [])):
                continue
            mine = value_key(values[row])
            found = [r for a in addresses[row] for said, r in refused.get(a, {}).items() if said != mine]
            if found:
                reviews[row].append(f"Row {min(found)} has the same email address and a different {column} - "
                                    "it may be a refusal")


# Words in a header that show a column holds phone numbers, for the "do not call" safety net only.
_ANY_PHONE_RE = re.compile(r"phone|mobile|mobil|telefon|teléfono|téléphone|whatsapp|portable|handy|ফোন|মোবাইল"
                           r"|(^|_)(tel|cell|contact_no|contact_number)($|_|\d)", re.I)
_CALL_WORDS = ("call", "phone", "sms", "whatsapp", "contact", "appel", "llam", "anruf", "ligar", "chiam", "bellen",
               "কল", "ফোন", "যোগাযোগ")
_MAIL_WORDS = ("mail", "newsletter", "unsub", "desabonn", "bounce", "infolettre", "nieuwsbrief", "ইমেল", "ইমেইল",
               "মেইল")
# Cells that refuse a call, whatever the column is called.
_NO_CALL_VALUES = {value_key(v) for v in (
    "do not call, don't call, dnc, do not contact, ne pas appeler, ne pas contacter, no llamar, no contactar, "
    "nicht anrufen, nicht kontaktieren, não ligar, não contactar, non chiamare, non contattare, niet bellen, "
    "niet contacteren, ফোন করবেন না, কল করবেন না, যোগাযোগ করবেন না").split(", ")}


def _phone_keys(value, country):
    """[(written with a country code?, full digits, national digits)] for each number in a cell."""
    keys = []
    for part in PHONE_LIST_SEP.split(str(value)):
        if re.search(r"\d[eE][+-]?\d", part):
            continue
        text = re.sub(r"(;\s*ext\s*=|\s*(ext\.?|extension|poste|x|#))\s*\d{1,6}\s*$", "", part.strip(), flags=re.I)
        text = re.sub(r"(?<=\d)\.0+$", "", text)
        if text.startswith(("+", "00")):
            text = re.sub(r"\(\s*0\s*\)", "", text)
        digits = re.sub(r"\D", "", text)
        if not 7 <= len(digits.lstrip("0")) <= 15 or len(set(digits.lstrip("0"))) == 1:  # 0000000000 links nobody
            continue
        plus = text.startswith("+") or digits.startswith("00")
        tries = [("+" + digits.lstrip("0"), None)] if plus else [(text, country or None)]
        if not plus and len(digits) >= 11:  # 8801712345678 without the +
            tries.append(("+" + digits, None))
        found = False
        for number_text, region in tries:
            try:
                number = phonenumbers.parse(number_text, region) if phonenumbers else None
            except phonenumbers.NumberParseException:
                continue
            if number and phonenumbers.is_valid_number(number):
                keys.append((True, f"{number.country_code}{number.national_number}", str(number.national_number)))
                found = True
                break
        if plus and not found:
            keys.append((True, digits.lstrip("0"), digits.lstrip("0")))
        if not plus:
            keys.append((False, digits.lstrip("0"), digits.lstrip("0")))
    return keys


def review_refused_phones(table, rejects, reviews, settings):
    """A "do not call" belongs to the phone number: every other row with that number, directly or
    through a chain of shared numbers, needs a person. No value is changed."""
    columns = [c for c in table.columns if not c.startswith("_")]
    specs = settings["columns"]
    modes = {c: _merge_wins_mode(c, settings) for c in columns}
    phones = [c for c in columns if modes[c] == "off"
              and (specs.get(c, {}).get("phone") or _ANY_PHONE_RE.search(header_words(c)))]
    if not phones:
        return
    refusals = {}  # column -> {row: value}
    for column in columns:
        name = header_words(column)
        if modes[column] != "off":
            if any(w in name for w in _MAIL_WORDS) and not any(w in name for w in _CALL_WORDS):
                continue  # about email only
            said = {r: v for r, v in table[column].items() if _classify_flag(v, modes[column]) in ("win", "unclear")}
        elif column in phones:
            continue
        else:
            hits = {v for v in table[column].unique() if value_key(v) in _NO_CALL_VALUES}
            said = {r: v for r, v in table[column].items() if v in hits} if hits else {}
        if said:
            refusals[column] = said
    if not refusals:
        return
    links, owner = [], {}  # rows that share a number
    local, abroad = defaultdict(list), defaultdict(list)  # national digits -> rows, by how it was written
    for column in phones:
        spec = specs.get(column, {})
        country_col = spec.get("country_column")
        default = to_iso2(spec.get("default_country", "")) or ("BD" if spec.get("phone") == "bd" else "")
        countries = table[country_col].to_dict() if country_col in table.columns else {}
        cache = {}
        for row, value in table[column].items():
            if not value:
                continue
            country = (to_iso2(countries[row]) if countries.get(row, "").strip() else default)
            if (value, country) not in cache:
                cache[value, country] = _phone_keys(value, country)
            for written_abroad, full, national in cache[value, country]:
                key = (written_abroad, full)
                links.append([owner.setdefault(key, row), row])
                (abroad if written_abroad else local)[national].append(row)
    # A number written without a country code may be any number that ends the same way.
    for national, rows in local.items():
        links += [[rows[0], other] for other in abroad.get(national, [])]
    for group in _linked(links):
        for column, said in refusals.items():
            refusing = [r for r in group if r in said]
            if not refusing:
                continue
            values = {value_key(said[r]) for r in refusing}
            first = min(refusing)
            clear = modes[column] != "off" and any(_classify_flag(said[r], modes[column]) == "win" for r in refusing)
            for row in group:
                mine = table.at[row, column]
                if modes[column] == "off":
                    carries = row in said
                else:  # an unclear value only counts when nobody in the group said a clear no
                    carries = (_classify_flag(mine, modes[column]) == "win" if clear else value_key(mine) in values)
                if not carries and row not in rejects:
                    reviews[row].append(f"Row {first} refuses in {column} and shares a phone number with this row "
                                        "(directly or through other rows) - do not call before checking")
