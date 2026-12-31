"""Rule-based plain-language advice for a client file or completed RowMend run.

Usage:
    python -m cleaner.advisor file <input_file>
    python -m cleaner.advisor run <run_folder>

Never modifies files, never uses network/AI, and never prints client cell values.
"""

import argparse
from pathlib import Path
import re
import sys

from cleaner.client_report import _count_categories, _find_one, _read_csv, _safe_int
from cleaner.consent_terms import is_consent_column as _is_consent_col
from cleaner.constants import REASON, REVIEW
from cleaner.errors import CleanerError
from cleaner.io.readers import read_table
from cleaner.merge_review import OUTPUT_NAME as MERGE_REVIEW_NAME
from cleaner.profile import profile_table
from cleaner.report_categories import MERGED_INTO_RE, shown_names
from cleaner.rules.dates import NUMERIC_DATE, detect_date_order, split_time
from cleaner.rules.numbers import BANGLA_DIGITS

ROW_LIMIT = 100_000
LEADING_ZERO_RE = re.compile(r"0\d+")
ROLE_GROUPS = (
    ("email", ("email",)), ("phone", ("phone", "phone (Bangladesh)")),
    ("date", ("date",)), ("country", ("country",)),
    ("name", ("person name",)), ("company", ("company",)),
)


def _has_leading_zeros(series):
    return any(LEADING_ZERO_RE.fullmatch(str(v).strip()) for v in series.iloc[:5000])


def _has_mixed_dates(series):
    numeric = [split_time(str(v).strip().translate(BANGLA_DIGITS))[0]
               for v in series.iloc[:5000] if NUMERIC_DATE.match(str(v).strip())]
    return bool(numeric) and detect_date_order(numeric)[0] == "mixed"


def advise_file(input_file):
    """Return ordered list of (title, why, action) tuples for an input file."""
    path = Path(input_file)
    if not path.is_file():
        raise CleanerError(f"Could not find input file: {path}")
    return _advise_dataframe(read_table(path))


def _advise_dataframe(df):
    """Compute privacy-safe advice items from a loaded DataFrame."""
    rows = len(df)
    if rows == 0:
        return [("The file has no data rows.",
                 "Cleaning cannot produce records from an empty table.",
                 "Ask the client for a fresh export containing data rows.")]

    prof = profile_table(df)
    cols = prof["columns"]
    names = shown_names(df.columns)  # never show cells that sit where the column names should be
    show = lambda column: names.get(str(column), str(column))
    items = []
    if any(show(column) != str(column) for column in df.columns if not str(column).startswith("_")):
        items.append((0, "The first row looks like data, not column names.",
                      "Without column names nothing can be matched to the right field, and names are not shown here.",
                      "Ask the client for a file with a header row."))

    if rows > ROW_LIMIT:
        items.append((1, f"Large file: {rows:,} rows (over {ROW_LIMIT:,}).",
                      "Standard quote limits are 100,000 rows and large runs use more time and memory.",
                      "Confirm scope/pricing with the client before running."))
    consent_cols = [show(c["column"]) for c in cols if _is_consent_col(c["column"])]
    if consent_cols:
        items.append((2, f"Consent/suppression column(s) looks like: {', '.join(consent_cols)}.",
                      "Opt-out and bounce protection must never be lost during merges or exports.",
                      "Keep them mapped and verify merge consent rules in the client settings."))
    garbled_cols = [show(c["column"]) for c in cols if c.get("garbled")]
    if garbled_cols:
        items.append((3, f"Garbled text looks like wrong encoding in: {', '.join(garbled_cols)}.",
                      "Bad encoding breaks names, cities, and duplicate matching.",
                      'Try setting "read": {"fix_mojibake": true} in client settings.'))
    mixed_cols = [show(c["column"]) for c in cols if c["kind"] == "date" and _has_mixed_dates(df[c["column"]])]
    if mixed_cols:
        items.append((4, f"Mixed day/month date order looks like an issue in: {', '.join(mixed_cols)}.",
                      "Values like 03/04/2025 can be interpreted two different ways.",
                      "Ask the client which date order is standard before finalizing settings."))
    zero_cols = [show(c["column"]) for c in cols if c["kind"] != "empty" and _has_leading_zeros(df[c["column"]])]
    if zero_cols:
        items.append((5, f"Leading zeros look present in: {', '.join(zero_cols)}.",
                      "Postal codes, phones, or IDs lose leading zeros if treated as numbers.",
                      "Keep those columns as text and avoid re-saving in Excel without text formatting."))
    if rows == 1:
        items.append((6, "Only 1 data row was found.",
                      "Duplicate checks and pattern rules have very little context on a single row.",
                      "Confirm this is not a partial export before running a full job."))

    found = [f"{label}: {', '.join(ns)}" for label, kinds in ROLE_GROUPS
             if (ns := [show(c["column"]) for c in cols if c["kind"] in kinds])]
    if found:
        items.append((7, "Detected column roles — " + "; ".join(found) + ".",
                      "Column roles are guessed from headers and patterns.",
                      "Check each column mapping in the client settings before cleaning."))

    checks = []
    if prof["duplicate_rows"]:
        checks.append(f"duplicate rules ({prof['duplicate_rows']:,} exact duplicate row(s) found)")
    if any(c.get("odd") for c in cols):
        checks.append("unicode_cleanup")
    if any(c["empty"] for c in cols):
        checks.append("missing-value rules")
    if checks:
        items.append((8, "Settings to check: " + ", ".join(checks) + ".",
                      "Defaults may be stricter or looser than the client expects.",
                      "Review suggested settings with the intake form before running crm_job."))
    return [(t, w, a) for _, t, w, a in sorted(items, key=lambda x: x[0])]


def advise_run(run_folder):
    """Return ordered list of (title, why, action) tuples for a completed run folder."""
    folder = Path(run_folder)
    if not folder.exists() or not folder.is_dir():
        raise CleanerError(f"Run folder does not exist or is not a folder: {folder}")

    cleaned, review = _read_csv(_find_one(folder, "*_cleaned.csv")), _read_csv(_find_one(folder, "*_review.csv"))
    errors, summary = _read_csv(_find_one(folder, "*_errors.csv")), _read_csv(_find_one(folder, "*_summary.csv"))
    total = len(cleaned) + len(review) + len(errors)
    rows_read = _safe_int(summary.iloc[0].get("Rows Read", ""), total) if not summary.empty else total
    denom = rows_read or 1
    items = []

    merged = sum(1 for v in errors[REASON] if MERGED_INTO_RE.search(str(v))) if REASON in errors.columns else 0
    mr_path = folder / MERGE_REVIEW_NAME
    unchecked = merged
    if mr_path.is_file():
        mr = _read_csv(mr_path)
        if {"group", "decision"} <= set(mr.columns):
            active = mr[mr["group"].str.strip() != ""]
            unchecked = int((active["decision"].str.strip().str.casefold() != "correct").sum())

    if unchecked:
        items.append((1, f"{unchecked:,} merge row(s) still need to be checked.",
                      "Approval refuses delivery until every merge decision says 'correct'.",
                      f"Open {MERGE_REVIEW_NAME}, review each group, and fill in the decision column."))
    items.append((2, f"Row split: {len(cleaned):,} cleaned, {len(review):,} in review ({len(review) / denom * 100:.1f}%), "
                  f"{len(errors):,} rejected ({len(errors) / denom * 100:.1f}%) out of {rows_read:,} row(s).",
                  "High review or rejection shares may mean a setting rule does not match the client's file.",
                  "Check whether the review and error shares look reasonable for this job."))

    rev_cats = _count_categories(review[REVIEW], split_semi=True) if REVIEW in review.columns else []
    if rev_cats:
        items.append((3, "Most common review reason categories: " + ", ".join(f"{c} ({n:,})" for c, n in rev_cats[:3]) + ".",
                      "Rows in review need a person to decide whether to fix, keep, or drop them.",
                      "Adjust rules only if the client confirmed a different expectation."))
    err_cats = _count_categories(errors[REASON], split_semi=True) if REASON in errors.columns else []
    if err_cats:
        items.append((4, "Most common rejection reason categories: " + ", ".join(f"{c} ({n:,})" for c, n in err_cats[:3]) + ".",
                      "Rejected rows stay untouched in *_errors.csv with their original values.",
                      "Share *_errors.csv and merge_map.csv so the client can see why rows were removed."))

    next_step = ("Finish checking merge_review.csv, then run crm_job with --approve."
                 if unchecked else "Run check_run and crm_job with --approve when you are ready to copy files to deliver/.")
    items.append((5, "Next step before delivery.",
                  "Delivery should happen only after checks and merge reviews are complete.", next_step))
    return [(t, w, a) for _, t, w, a in sorted(items, key=lambda x: x[0])]


def format_advice(items):
    return "\n".join(f"{i}. {t}\n   Why: {w}\n   What to do: {a}" for i, (t, w, a) in enumerate(items, start=1))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Plain-language rule-based advice (no AI, no network).")
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("file", help="Inspect an input file before cleaning.").add_argument("path")
    sub.add_parser("run", help="Inspect a completed run folder.").add_argument("path")
    args = parser.parse_args(argv)
    try:
        items = advise_file(args.path) if args.mode == "file" else advise_run(args.path)
    except (CleanerError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"Error: could not read the file ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print(format_advice(items))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
