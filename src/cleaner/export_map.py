"""Suggest a --map file for a run whose column names the export does not know.

Usage:
    python -m cleaner.export_map <run_folder> --target hubspot|salesforce
        [--records contacts|companies] --out my_map.json

The file is only a suggestion: open it, check it, then pass it with --map.
Only column names are read and printed, never values.
"""

import argparse, json, re, sys, unicodedata
from pathlib import Path

import pandas as pd

from cleaner.errors import CleanerError
from cleaner.exports import RECORD_TYPES, DEFAULT_MAPS, _find_cleaned, _is_consent_col, maps_for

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


def suggest_map(columns, target, records="contacts"):
    """Return ({column: header, "" or None}, {header: [columns that all matched it]})."""
    headers = maps_for(target, records)
    matches = {}
    result = {}
    for column in columns:
        if _is_consent_col(column):
            result[column] = ""  # the owner must give a header or null
            continue
        result[column] = None
        name = _normalise(column)
        for field, words in SYNONYMS.items():
            if field in headers and name in words:
                matches.setdefault(headers[field], []).append(column)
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
        frame = pd.read_csv(cleaned, dtype=str, nrows=0, encoding="utf-8-sig")
        columns = [c for c in frame.columns if not c.startswith("_")]
        mapping, clashes = suggest_map(columns, args.target, args.records)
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
