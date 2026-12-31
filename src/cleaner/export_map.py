"""Suggest a --map file for a run whose column names the export does not know.

Usage:
    python -m cleaner.export_map <run_folder> --target hubspot|salesforce
        [--records contacts|companies] --out my_map.json

The file is only a suggestion: open it, check it, then pass it with --map.
Column names and values are read; only names are printed, never values.
"""

import argparse, json, re, sys, unicodedata
from pathlib import Path

import pandas as pd

from cleaner.constants import EMAIL_PATTERN
from cleaner.errors import CleanerError
from cleaner.exports import RECORD_TYPES, DEFAULT_MAPS, _find_cleaned, may_hold_refusals, maps_for
from cleaner.profile_safety import is_company_column
from cleaner.rules.web import clean_url, is_url

# Short, fixed list. A column matches only if its WHOLE name (lower case, no accents,
# spaces and punctuation as "_") is one of these words. No guessing from parts of names.
SYNONYMS = {
    "first_name": ("first_name", "firstname", "prenom"),
    "last_name": ("last_name", "lastname", "surname"),
    "email": ("email", "e_mail", "email_address", "courriel"),
    "phone": ("phone", "phone_number", "telephone", "telephone1", "contact_phone", "mobile"),
    "company": ("company", "company_name", "business_name", "organisation", "organization",
                "organisation_name", "organization_name"),
    "job_title": ("job_title",),
    "website": ("website", "url", "web_site", "internet"),
    "address": ("address", "street_address", "adresse"),
    "city": ("city", "ville"),
    "state": ("state", "province"),
    "postal_code": ("postal_code", "postcode", "zip_code", "zip", "code_postal"),
    "country": ("country", "pays"),
    "lead_source": ("lead_source",),
    "lead_status": ("lead_status",),
}


def _normalise(name):
    text = unicodedata.normalize("NFKD", str(name).casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", "_", text).strip("_")


WEBSITE_WORDS = re.compile(r"(^|_)(website|web_site|site_web)($|_)")


def _mostly(values, test):
    """True when more than half of the filled values pass the test."""
    filled = [v.strip() for v in values if v.strip()]
    return 2 * sum(1 for v in filled if test(v)) > len(filled)


def _is_email(value):
    return bool(re.match(EMAIL_PATTERN, value))


def _is_web(value):
    address = clean_url(value)
    return not _is_email(value) and (is_url(address) or is_url(address, "domain"))


def suggest_map(columns, target, records="contacts", values=None, notes=None):
    """Return ({column: header, "" or None}, {header: [columns that all matched it]}).
    values: {column: cells}, so that names and values must agree. Explanations go into notes."""
    headers = maps_for(target, records)
    values, notes = values or {}, [] if notes is None else notes
    matches, partial, emails, result = {}, [], [], {}
    for column in columns:
        if may_hold_refusals(column, values.get(column, ())):
            result[column] = ""  # the owner must give a header or null
            continue
        result[column] = None
        name = _normalise(column)
        field = next((f for f, words in SYNONYMS.items() if f in headers and name in words), None)
        if field is None and column in values and WEBSITE_WORDS.search(name) and _mostly(values[column], _is_web):
            partial.append(column)
        if field is None:
            continue
        if column in values and field in ("website", "phone") and _mostly(values[column], _is_email):
            emails.append((column, field))
        elif column in values and field == "website" and not _mostly(values[column], _is_web):
            notes.append(f"{column}: the name says website but the values are not mostly web addresses; not mapped.")
        else:
            matches.setdefault(headers[field], []).append(column)
    email = headers.get("email")
    taken = email in matches
    for column, field in emails:  # the values say email, whatever the name says
        use = email is not None and not taken
        if use:
            matches.setdefault(email, []).append(column)
        notes.append(f"{column}: the name says {field} but the values are mostly email addresses; "
                     + (f"suggested as '{email}'." if use else "not mapped."))
    if partial and headers["website"] not in matches:
        matches[headers["website"]] = partial
    company = headers.get("company")
    if records == "companies" and company not in matches \
            and not any(is_company_column(c, list(values.get(c, []))) for c in columns):
        for column in columns:
            cells = values.get(column, [])
            if _normalise(column) in ("name", "nom") and not (cells and (_mostly(cells, _is_email)
                                                                         or _mostly(cells, _is_web))):
                matches.setdefault(company, []).append(column)
    clashes = {header: cols for header, cols in matches.items() if len(cols) > 1}
    for header, cols in matches.items():
        if header not in clashes:
            result[cols[0]] = header
    return result, clashes


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write a suggested export column map.")
    parser.add_argument("run_folder", help="Path to the completed run folder.")
    parser.add_argument("--target", required=True, choices=sorted(DEFAULT_MAPS))
    parser.add_argument("--records", default="contacts", choices=RECORD_TYPES)
    parser.add_argument("--out", required=True, help="New JSON file to write.")
    args = parser.parse_args(argv)
    try:
        cleaned = _find_cleaned(Path(args.run_folder))
        frame = pd.read_csv(cleaned, dtype=str, keep_default_na=False, encoding="utf-8-sig")
        columns = [c for c in frame.columns if not c.startswith("_")]
        notes = []
        mapping, clashes = suggest_map(columns, args.target, args.records, {c: list(frame[c]) for c in columns}, notes)
        with Path(args.out).open("x", encoding="utf-8") as handle:  # "x": never overwrite
            json.dump(mapping, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    except FileExistsError:
        print("Error: the --out file already exists. It was not changed; use a new name.", file=sys.stderr)
        return 1
    except (CleanerError, OSError, ValueError) as exc:
        text = str(exc) if isinstance(exc, (CleanerError, OSError)) else type(exc).__name__
        print(f"Error: {text}", file=sys.stderr)
        return 1

    print("Suggested pairs (check each one):")
    pairs = [f"  {column} -> {header}" for column, header in mapping.items() if header]
    print("\n".join(pairs) or "  none")
    unmapped = [column for column, header in mapping.items() if header is None]
    print(f"Unmapped columns (left out unless you edit the file): {', '.join(unmapped) or 'none'}")
    for note in notes:
        print(note)
    for header, cols in clashes.items():
        print(f"Not mapped: more than one column matches '{header}': {', '.join(cols)}. Choose one.")
    consent = [column for column, header in mapping.items() if header == ""]
    if consent:
        print(f"Consent/suppression columns: {', '.join(consent)}. Replace each \"\" in the file with "
              "a CRM header, or with null to leave it out. Export refuses until you do.")
    print(f"Written: {Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
