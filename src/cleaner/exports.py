"""Export *_cleaned.csv from a RowMend run to HubSpot or Salesforce import CSV.

Usage:
    python -m cleaner.exports <run_folder> --target hubspot|salesforce [--map my_map.json]
"""

import argparse, csv, json, re, sys
from pathlib import Path

import pandas as pd

from cleaner.errors import CleanerError

DEFAULT_MAPS = {
    "hubspot": {
        "first_name": "First Name", "last_name": "Last Name", "email": "Email",
        "phone": "Phone Number", "company": "Company Name", "job_title": "Job Title",
        "website": "Website URL", "address": "Street Address", "city": "City",
        "state": "State/Region", "postal_code": "Postal Code", "country": "Country/Region",
    },
    "salesforce": {
        "first_name": "First Name", "last_name": "Last Name", "email": "Email",
        "phone": "Phone", "company": "Company", "job_title": "Title",
        "website": "Website", "address": "Street", "city": "City",
        "state": "State/Province", "postal_code": "Zip/Postal Code", "country": "Country",
        "lead_source": "Lead Source", "lead_status": "Lead Status",
    },
}
# Same consent/suppression terms used by cleaner.checks.merge.
CONSENT_TERMS = (
    "unsub", "opt_out", "optout", "opted_out", "optedout", "opted_in", "optedin", "do_not", "donot",
    "no_contact", "dnc", "bounce", "opt_in", "optin", "consent", "subscribed",
)
SAFE_NUM_OR_PHONE = re.compile(r"[+-](?:\d+(?:[.,]\d+)?|\s*\d[\d\s().\-]*(?:;ext=\d+)?)\Z")


def _find_cleaned(folder):
    """Return the single *_cleaned.csv in folder, or raise CleanerError."""
    matches = sorted(p for p in folder.glob("*_cleaned.csv") if p.is_file())
    if len(matches) != 1:
        raise CleanerError(
            f"Expected exactly 1 file matching '*_cleaned.csv' in '{folder}', found {len(matches)}."
        )
    return matches[0]


def _is_consent_col(name):
    """Return True if a column name looks like unsubscribe/opt-out/dnc/bounce/consent."""
    norm = re.sub(r"[\W_]+", "_", str(name).casefold())
    return any(term in norm for term in CONSENT_TERMS)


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


def _skip_reason(row, target, mapping):
    """Return a reason string if required fields for target are missing, else ''."""
    def has(field):  # any column that fills that CRM field counts, whatever --map calls it
        headers = {DEFAULT_MAPS[target][field], mapping.get(field)} - {None, ""}
        return any(row.get(c, "").strip() for c, header in mapping.items() if header in headers)

    if target == "hubspot":
        return "" if (has("email") or has("first_name") or has("last_name")) else "Missing email and name"
    missing = [col for col in ("last_name", "company") if not has(col)]
    return f"Missing {', '.join(missing)}" if missing else ""


def export_run(run_folder, target, custom_map=None):
    """Build export_<target>.csv and export_<target>_skipped.csv from *_cleaned.csv."""
    if target not in DEFAULT_MAPS:
        raise CleanerError(f"Unknown target '{target}'. Choose 'hubspot' or 'salesforce'.")
    folder = Path(run_folder)
    if not folder.exists() or not folder.is_dir():
        raise CleanerError(f"Run folder does not exist or is not a folder: {folder}")

    mapping = dict(DEFAULT_MAPS[target])
    if custom_map is not None:
        if not isinstance(custom_map, dict):
            raise CleanerError("--map must be a JSON object of {our_column: target_header_or_null}.")
        mapping.update(custom_map)

    cleaned_path = _find_cleaned(folder)
    df = pd.read_csv(cleaned_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    data_cols = [c for c in df.columns if not c.startswith("_")]

    # Never drop consent/suppression columns silently.
    unmapped_consent = [c for c in data_cols if _is_consent_col(c) and c not in mapping]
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

    out_path = folder / f"export_{target}.csv"
    skipped_path = folder / f"export_{target}_skipped.csv"
    exported = skipped = formula_fixed = 0

    with (
        out_path.open("w", encoding="utf-8", newline="") as out_f,
        skipped_path.open("w", encoding="utf-8", newline="") as skip_f,
    ):
        out_w, skip_w = csv.writer(out_f), csv.writer(skip_f)
        out_w.writerow([_safe_cell(h)[0] for h in out_headers])
        skip_w.writerow([*(_safe_cell(c)[0] for c in data_cols), "skip_reason"])

        for rec in df.to_dict(orient="records"):
            reason = _skip_reason(rec, target, mapping)
            if reason:
                row_vals = []
                for col in data_cols:
                    val, changed = _safe_cell(rec.get(col, ""))
                    formula_fixed += int(changed)
                    row_vals.append(val)
                skip_w.writerow([*row_vals, reason])
                skipped += 1
            else:
                row_vals = []
                for col, _ in kept_pairs:
                    val, changed = _safe_cell(rec.get(col, ""))
                    formula_fixed += int(changed)
                    row_vals.append(val)
                out_w.writerow(row_vals)
                exported += 1

    return {
        "export_path": out_path,
        "skipped_path": skipped_path,
        "total": len(df),
        "exported": exported,
        "skipped": skipped,
        "dropped_columns": dropped_cols,
        "formula_fixed": formula_fixed,
    }


def main(argv=None):
    """CLI entry point: print only counts, column names, and output file paths."""
    parser = argparse.ArgumentParser(description="Export *_cleaned.csv for HubSpot or Salesforce.")
    parser.add_argument("run_folder", help="Path to the completed run folder.")
    parser.add_argument("--target", required=True, choices=sorted(DEFAULT_MAPS))
    parser.add_argument("--map", dest="map_file", help="Optional JSON file overriding column mappings.")
    args = parser.parse_args(argv)
    try:
        custom_map = (
            json.loads(Path(args.map_file).read_text(encoding="utf-8-sig"))
            if args.map_file
            else None
        )
        res = export_run(args.run_folder, args.target, custom_map)
    except (CleanerError, OSError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:  # a damaged or re-saved file; no file content is shown
        print(f"Error: could not read a file ({type(exc).__name__}).", file=sys.stderr)
        return 1

    print(f"Exported {res['exported']} row(s), skipped {res['skipped']} row(s) "
          f"(total {res['total']}) -> {res['export_path']}")
    print(f"Skipped rows file: {res['skipped_path']}")
    print(f"Formula-safe cells prefixed with apostrophe: {res['formula_fixed']}")
    if res["dropped_columns"]:
        print(f"Left out columns (not mapped): {', '.join(res['dropped_columns'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
