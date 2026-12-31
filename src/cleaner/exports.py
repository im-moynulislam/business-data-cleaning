"""Export *_cleaned.csv from a RowMend run to HubSpot or Salesforce import CSV.

Usage:
    python -m cleaner.exports <run_folder> --target hubspot|salesforce
        [--records contacts|companies] [--map my_map.json] [--country NAME (salesforce only)]
"""

import argparse, csv, io, json, os, re, shlex, sys
from collections import Counter
from pathlib import Path

import pandas as pd

from cleaner.consent_terms import is_consent_column as _is_consent_col
from cleaner.consent_terms import may_hold_refusals
from cleaner.errors import CleanerError
from cleaner.export_salesforce import SalesforceRules, print_salesforce

DEFAULT_MAPS = {
    "hubspot": {
        "first_name": "First Name", "last_name": "Last Name", "email": "Email",
        "phone": "Phone Number", "company": "Company Name", "job_title": "Job Title",
        "website": "Website URL", "address": "Street Address", "city": "City",
        "state": "State/Region", "postal_code": "Postal Code", "country": "Country/Region",
    },
    "salesforce": {
        "first_name": "First Name", "last_name": "Last Name", "email": "Email",
        "phone": "Phone", "company": "Account Name", "job_title": "Title",
        "website": "Website", "address": "Mailing Street", "city": "Mailing City",
        "state": "Mailing State/Province", "postal_code": "Mailing Zip/Postal Code",
        "country": "Mailing Country",
        "lead_source": "Lead Source", "lead_status": "Lead Status",
    },
}
# Company (organisation) imports: HubSpot Companies and Salesforce Accounts.
# These header names are NOT verified against the live products (see docs/EXPORTS.md).
COMPANY_MAPS = {
    "hubspot": {
        "company": "Company name", "website": "Website URL", "phone": "Phone number",
        "address": "Street address", "city": "City", "state": "State/Region",
        "postal_code": "Postal code", "country": "Country/Region",
    },
    "salesforce": {
        "company": "Account Name", "website": "Website", "phone": "Phone",
        "address": "Billing Street", "city": "Billing City", "state": "Billing State/Province",
        "postal_code": "Billing Zip/Postal Code", "country": "Billing Country",
    },
}
RECORD_TYPES = ("contacts", "companies")
WARN_SKIPPED_SHARE = 0.20
SAFE_NUM_OR_PHONE = re.compile(r"[+-](?:\d+(?:[.,]\d+)?|\s*\d[\d\s().\-]*(?:;ext=\d+)?)\Z")
# Lower these constants in tests to verify splitting without creating huge files.
HUBSPOT_MAX_ROWS = 1_048_575  # data rows; the header is one more line
HUBSPOT_MAX_BYTES = 20 * 1024 * 1024


def _find_cleaned(folder):
    """Return the single *_cleaned.csv in folder, or raise CleanerError."""
    matches = sorted(p for p in folder.glob("*_cleaned.csv") if p.is_file())
    if len(matches) != 1:
        raise CleanerError(
            f"Expected exactly 1 file matching '*_cleaned.csv' in '{folder}', found {len(matches)}."
        )
    return matches[0]


def _safe_cell(value):
    """Protect against spreadsheet formula injection; return (value, changed)."""
    text = str(value)
    if not text:
        return "", False
    if text[0] in ("=", "@", "\t"):
        return "'" + text, True
    if text[0] in ("+", "-") and not SAFE_NUM_OR_PHONE.match(text):
        return "'" + text, True
    return text, False


def maps_for(target, records="contacts"):
    """Return the default {our_column: CRM header} map for one target and record type."""
    if target not in DEFAULT_MAPS:
        raise CleanerError(f"Unknown target '{target}'. Choose 'hubspot' or 'salesforce'.")
    if records not in RECORD_TYPES:
        raise CleanerError(f"Unknown --records '{records}'. Choose 'contacts' or 'companies'.")
    return (DEFAULT_MAPS if records == "contacts" else COMPANY_MAPS)[target]


def _field_headers(field, target, mapping, records):
    """CRM headers that mean this field. Company names count only for --records companies."""
    company = COMPANY_MAPS[target].get(field) if records == "companies" else None
    old = "Company" if (target, field, records) == ("salesforce", "company", "contacts") else None
    return {DEFAULT_MAPS[target].get(field), company, old, mapping.get(field)} - {None, ""}


def _has_multi_value(row, target, mapping, records):
    """True if an email or phone column holds a ';'-separated list (ignoring ';ext=' extensions)."""
    for field in ("email", "phone"):
        headers = _field_headers(field, target, mapping, records)
        for col, header in mapping.items():
            if header in headers:
                val = row.get(col, "")
                if field == "email" and ";" in val:
                    return True
                if field == "phone" and re.search(r";(?!ext=)", val, re.IGNORECASE):
                    return True
    return False


def _skip_reason(row, target, mapping, records="contacts"):
    """Return a reason string if a row cannot be imported cleanly, else ''."""
    if _has_multi_value(row, target, mapping, records):
        return "more than one value: choose one"

    def has(field):  # any column that fills that CRM field counts, whatever --map calls it
        headers = _field_headers(field, target, mapping, records)
        return any(row.get(c, "").strip() for c, header in mapping.items() if header in headers)

    if records == "companies":
        return "" if (has("company") or has("website")) else "Missing company name and website"
    if target == "hubspot":
        return "" if (has("email") or has("first_name") or has("last_name")) else "Missing email and name"
    missing = [col for col in ("last_name", "company") if not has(col)]
    return f"Missing {', '.join(missing)}" if missing else ""


def _csv_line_bytes(row):
    """Return exact UTF-8 byte length of a CSV row as csv.writer writes it."""
    buf = io.StringIO()
    csv.writer(buf).writerow(row)
    return len(buf.getvalue().encode("utf-8"))


def _remove_stale_exports(folder, target):
    """Delete prior export files for target so old parts never mix with a new export."""
    for pattern in (f"export_{target}.csv", f"export_{target}_part*.csv", f"export_{target}_skipped.csv"):
        for old in folder.glob(pattern):
            if old.is_file():
                old.unlink()


def _write_hubspot_exports(folder, headers, rows):
    """Write export_hubspot.csv or split into export_hubspot_partN.csv within limits."""
    header_bytes = _csv_line_bytes(headers)
    if header_bytes >= HUBSPOT_MAX_BYTES:
        raise CleanerError("The HubSpot header row alone exceeds the file size limit.")
    chunks, current, current_bytes = [], [], header_bytes
    for row in rows:
        row_bytes = _csv_line_bytes(row)
        if header_bytes + row_bytes > HUBSPOT_MAX_BYTES:
            raise CleanerError("A single row exceeds the HubSpot file size limit and cannot be split.")
        if current and (len(current) >= HUBSPOT_MAX_ROWS or current_bytes + row_bytes > HUBSPOT_MAX_BYTES):
            chunks.append(current)
            current, current_bytes = [], header_bytes
        current.append(row)
        current_bytes += row_bytes
    if current or not chunks:
        chunks.append(current)

    if len(chunks) == 1:
        paths = [folder / "export_hubspot.csv"]
    else:
        paths = [folder / f"export_hubspot_part{i}.csv" for i in range(1, len(chunks) + 1)]
    for path, part_rows in zip(paths, chunks):
        with path.open("w", encoding="utf-8", newline="") as out_f:
            writer = csv.writer(out_f)
            writer.writerow(headers)
            writer.writerows(part_rows)
    return paths


def _quoted(text):
    """Quote for PowerShell on Windows (single quotes keep $ literal), for the shell elsewhere."""
    text = str(text)
    return "'" + text.replace("'", "''") + "'" if os.name == "nt" else shlex.quote(text)


def map_command(run_folder, target, records, out_folder):
    """The exact export_map command to run next, with an --out name that is still free."""
    out, number = Path(out_folder).resolve() / "my_map.json", 2
    while out.exists():
        out, number = out.with_name(f"my_map_{number}.json"), number + 1
    return (f"python -m cleaner.export_map {_quoted(Path(run_folder).resolve())} --target {target} "
            f"--records {records} --out {_quoted(out)}")


def nothing_exported(res):
    """True when there were cleaned rows but not one of them could be exported."""
    return res["total"] > 0 and res["exported"] == 0


def print_skips(res, command):
    """Print skipped counts by reason (reasons and numbers only) and warn above 20%."""
    if not res["skipped"]:
        print("Skipped by reason: none")
        return
    print("Skipped by reason:")
    for reason, count in sorted(res["reasons"].items()):
        print(f"  {reason}: {count}")
    if res["skipped"] / res["total"] > WARN_SKIPPED_SHARE:
        print(f"WARNING: {res['skipped']} of {res['total']} rows were skipped (more than 20%). "
              "Do not deliver until you know why.\n"
              f"  1. Open {res['skipped_path'].name} in the run folder.\n"
              "  2. A list of organisations (no person names) needs: --records companies\n"
              f"  3. If columns are not recognised, make a map, check it, then run again with --map:\n"
              f"     {command}")


def check_country(target, country):
    if country is not None and target != "salesforce":
        raise CleanerError("--country works only with --target salesforce.")


def export_run(run_folder, target, custom_map=None, records="contacts", country=None, disputed=(), required=()):
    """Build export_<target>.csv (or parts for HubSpot) and export_<target>_skipped.csv."""
    defaults = maps_for(target, records)
    check_country(target, country)
    folder = Path(run_folder).resolve()  # so every printed path is a full path
    if not folder.exists() or not folder.is_dir():
        raise CleanerError(f"Run folder does not exist or is not a folder: {folder}")

    mapping = dict(defaults)
    if custom_map is not None:
        if not isinstance(custom_map, dict):
            raise CleanerError("--map must be a JSON object of {our_column: target_header_or_null}.")
        if any(v is not None and not isinstance(v, str) for v in custom_map.values()):
            raise CleanerError("Every value in --map must be a CRM header in quotes, or null.")
        mapping.update(custom_map)

    cleaned_path = _find_cleaned(folder)
    df = pd.read_csv(cleaned_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    data_cols = [c for c in df.columns if not c.startswith("_")]

    # Never drop consent/suppression columns silently.
    # "" (as export_map writes it) is not a decision yet: it needs a header or null.
    unmapped_consent = [c for c in data_cols if (c in required or may_hold_refusals(c, df[c]))
                        and (c not in mapping or (mapping[c] is not None and not mapping[c].strip()))]
    if unmapped_consent:
        raise CleanerError(
            "Consent/suppression column(s) are not mapped: "
            f"{', '.join(unmapped_consent)}. "
            "Add them to --map (or map to null to leave them out on purpose)."
        )

    kept_pairs = [(c, mapping[c]) for c in data_cols if mapping.get(c)]
    dropped_cols = [c for c in data_cols if not mapping.get(c)]
    out_headers = [header for _, header in kept_pairs]
    if len(set(out_headers)) != len(out_headers):
        raise CleanerError("Two columns are mapped to the same CRM header. Map one of them to null in --map.")
    rules = SalesforceRules(kept_pairs, records, country, disputed) if target == "salesforce" else None
    if rules:
        out_headers = rules.headers

    _remove_stale_exports(folder, target)
    out_path = folder / f"export_{target}.csv"
    skipped_path = folder / f"export_{target}_skipped.csv"
    safe_headers = [_safe_cell(h)[0] for h in out_headers]
    exported_rows = []
    exported = skipped = formula_fixed = 0
    reasons = Counter()

    with skipped_path.open("w", encoding="utf-8", newline="") as skip_f:
        skip_w = csv.writer(skip_f)
        skip_w.writerow([*(_safe_cell(c)[0] for c in data_cols), "skip_reason"])
        for rec in df.to_dict(orient="records"):
            reason = _skip_reason(rec, target, mapping, records) or (rules.problem(rec) if rules else "")
            if reason:
                row_vals = []
                for col in data_cols:
                    val, changed = _safe_cell(rec.get(col, ""))
                    formula_fixed += int(changed)
                    row_vals.append(val)
                skip_w.writerow([*row_vals, reason])
                skipped += 1
                reasons[reason] += 1
            else:
                row_vals = []
                for value in rules.values(rec) if rules else [rec.get(col, "") for col, _ in kept_pairs]:
                    val, changed = _safe_cell(value)
                    formula_fixed += int(changed)
                    row_vals.append(val)
                exported_rows.append(row_vals)
                exported += 1

    if target == "hubspot":
        export_paths = _write_hubspot_exports(folder, safe_headers, exported_rows)
        out_path = export_paths[0]
    else:
        with out_path.open("w", encoding="utf-8", newline="") as out_f:
            out_w = csv.writer(out_f)
            out_w.writerow(safe_headers)
            out_w.writerows(exported_rows)
        export_paths = [out_path]
    if len(export_paths) > 1:
        print(f"Warning: HubSpot export split into {len(export_paths)} parts to stay within limits.")

    return {
        "export_path": out_path,
        "export_paths": export_paths,
        "parts": len(export_paths),
        "skipped_path": skipped_path,
        "total": len(df),
        "exported": exported,
        "skipped": skipped,
        "reasons": dict(reasons),
        "dropped_columns": dropped_cols,
        "formula_fixed": formula_fixed,
        "salesforce": rules.report() if rules else None,
    }


def main(argv=None):
    """CLI entry point: print only counts, column names, and output file paths."""
    parser = argparse.ArgumentParser(description="Export *_cleaned.csv for HubSpot or Salesforce.")
    parser.add_argument("run_folder", help="Path to the completed run folder.")
    parser.add_argument("--target", required=True, choices=sorted(DEFAULT_MAPS))
    parser.add_argument("--map", dest="map_file", help="Optional JSON file overriding column mappings.")
    parser.add_argument("--records", default="contacts", choices=RECORD_TYPES,
                        help="'companies' for lists of organisations without person names.")
    parser.add_argument("--country", help="Salesforce only: YOUR country name for rows that have none.")
    args = parser.parse_args(argv)
    command = None
    try:
        check_country(args.target, args.country)
        if Path(args.run_folder).is_dir():
            command = map_command(args.run_folder, args.target, args.records, args.run_folder)
        custom_map = (
            json.loads(Path(args.map_file).read_text(encoding="utf-8-sig"))
            if args.map_file
            else None
        )
        res = export_run(args.run_folder, args.target, custom_map, args.records, args.country)
    except (CleanerError, OSError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        print("export: FAILED")
        if command and isinstance(exc, CleanerError):
            print(f"Next, make a column map, check it, then export again with --map:\n  {command}")
        return 1
    except ValueError as exc:  # a damaged or re-saved file; no file content is shown
        print(f"Error: could not read a file ({type(exc).__name__}).", file=sys.stderr)
        print("export: FAILED")
        return 1

    target_label = f"{res['parts']} part(s)" if res["parts"] > 1 else str(res["export_path"])
    if res["parts"] > 1:
        target_label += ": " + ", ".join(map(str, res["export_paths"]))
    print(f"Exported {res['exported']} row(s), skipped {res['skipped']} row(s) "
          f"(total {res['total']}) -> {target_label}")
    print(f"Skipped rows file: {res['skipped_path']}")
    print(f"Formula-safe cells prefixed with apostrophe: {res['formula_fixed']}")
    if res["dropped_columns"]:
        print(f"Left out columns (not mapped): {', '.join(res['dropped_columns'])}")
    print_salesforce(res)
    print_skips(res, command)
    if nothing_exported(res):
        print(f"export: FAILED (0 of {res['total']} rows exported). Do not import or send these files.")
        print(f"Next, make a column map, check it, then export again with --map:\n  {command}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
