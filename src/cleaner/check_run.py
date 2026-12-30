"""Check a completed RowMend run folder against its original input file."""

import argparse, json, re, sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import pandas as pd

from cleaner.columns import match_columns
from cleaner.constants import NUMBER_TYPES, ROW
from cleaner.errors import CleanerError
from cleaner.io.readers import read_table
from cleaner.reports.inventory import with_number_columns
from cleaner.rules.derive import derived_names
from cleaner.settings.load import load_client

CSV_ENCODING = "utf-8-sig"
# In text columns a leading "+" or zero is part of a phone number or a code.
ANY_NUMBER = re.compile(r"[+-]?[0-9]+([.][0-9]+)?")  # number columns only
PLAIN_NUMBER = re.compile(r"-?(0|[1-9][0-9]*)([.][0-9]+)?")


def _find_one(folder, pattern):
    """Return the single file matching pattern in folder, or raise CleanerError."""
    matches = sorted(p for p in folder.glob(pattern) if p.is_file() and p.name != "merge_review.csv")
    if len(matches) != 1:
        raise CleanerError(
            f"Expected exactly 1 file matching '{pattern}' in '{folder}', found {len(matches)}."
        )
    return matches[0]


def _read_csv(path):
    """Read a run CSV strictly as text so values are not altered."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding=CSV_ENCODING)


def _same_value(left, right, pattern=PLAIN_NUMBER):
    """Return True if two strings are identical or represent the same finite number."""
    if left == right:
        return True
    return bool(pattern.fullmatch(left) and pattern.fullmatch(right)) and Decimal(left) == Decimal(right)


def _load_input(input_file, settings):
    """Read the input table and map its headers the same way pipeline.py does."""
    df = read_table(Path(input_file), None, settings.get("read"))
    mapping, missing = match_columns(df.columns, settings)
    missing = [m for m in missing if m not in derived_names(settings.get("derive"))]
    if missing:
        raise CleanerError(f"Input file is missing required column(s): {missing}")
    return df.rename(columns=mapping)


def _row_numbers(frame, label, problems):
    """Extract _source_row values as strings and report missing/blank values."""
    if ROW not in frame.columns:
        problems.append(f"{label} file is missing '{ROW}' column.")
        return []
    rows = [str(v).strip() for v in frame[ROW]]
    for idx, val in enumerate(rows, start=1):
        if not val:
            problems.append(f"{label} entry {idx}: missing '{ROW}'.")
        elif not val.isdecimal():  # a damaged file may hold client data here: never print it
            problems.append(f"{label} entry {idx}: '{ROW}' is not a row number.")
    return [v for v in rows if v.isdecimal()]


def check_run(input_file, settings, run_folder):
    """Verify a run folder against its input file. Return a list of problem descriptions."""
    folder = Path(run_folder)
    if not folder.exists() or not folder.is_dir():
        return [f"Run folder does not exist or is not a folder: {folder}"]

    renamed = _load_input(input_file, settings)
    cleaned = _read_csv(_find_one(folder, "*_cleaned.csv"))
    review = _read_csv(_find_one(folder, "*_review.csv"))
    errors = _read_csv(_find_one(folder, "*_errors.csv"))
    changes = _read_csv(_find_one(folder, "*_changes.csv"))
    summary = _read_csv(_find_one(folder, "*_summary.csv"))

    problems = []  # 1. row counts against input and summary
    in_count, c_count, r_count, e_count = len(renamed), len(cleaned), len(review), len(errors)
    if in_count != c_count + r_count + e_count:
        problems.append(f"Count mismatch: input={in_count}, cleaned+review+errors={c_count + r_count + e_count}.")
    for col, actual in (
        ("Rows Read", in_count), ("Cleaned Records", c_count),
        ("Needs Review", r_count), ("Rejected Records", e_count),
    ):
        if summary.empty or col not in summary.columns:
            problems.append(f"Summary file is missing column '{col}'.")
            continue
        raw = str(summary.iloc[0][col]).strip()
        try:
            expected = int(raw)
        except ValueError:
            problems.append(f"Summary column '{col}' is not a valid integer.")
        else:
            if expected != actual:
                problems.append(f"Summary mismatch for '{col}': expected {expected}, found {actual}.")

    # 2. Every input row number must appear in exactly one of cleaned, review, errors.
    input_ids = {str(idx) for idx in renamed.index}
    c_rows = _row_numbers(cleaned, "cleaned", problems)
    r_rows = _row_numbers(review, "review", problems)
    e_rows = _row_numbers(errors, "errors", problems)
    seen_counts = Counter(c_rows + r_rows + e_rows)
    for row_id in sorted(input_ids):
        count = seen_counts.get(row_id, 0)
        if count == 0:
            problems.append(f"Row {row_id}: missing from cleaned, review, and errors.")
        elif count > 1:
            problems.append(f"Row {row_id}: appears {count} times across output files.")
    for row_id in sorted(set(seen_counts) - input_ids):
        problems.append(f"Row {row_id}: present in output but not in input.")
    # Compare only input columns, excluding derived and internal ('_') columns.
    ignored = set(derived_names(settings.get("derive")))
    check_cols = [c for c in renamed.columns if not str(c).startswith("_") and c not in ignored]
    input_map = {str(idx): rec for idx, rec in zip(renamed.index, renamed.to_dict(orient="records"))}

    # 3. Errors rows must keep original input values exactly.
    for rec in errors.to_dict(orient="records"):
        row_id = str(rec.get(ROW, "")).strip()
        if row_id not in input_map:
            continue
        orig = input_map[row_id]
        for col in check_cols:
            if col not in rec:
                problems.append(f"Row {row_id}, column '{col}': missing from errors file.")
            elif str(rec[col]) != ("" if pd.isna(orig[col]) else str(orig[col])):
                problems.append(f"Row {row_id}, column '{col}': errors value differs from input.")

    # 5. Build lookup of changes and flag any entry not in cleaned or review.
    specs = (with_number_columns(settings) if settings.get("inventory") else settings)["columns"]
    shapes = {c: ANY_NUMBER for c, s in specs.items() if s.get("type") in NUMBER_TYPES}
    change_map = defaultdict(list)
    allowed_rows = set(c_rows) | set(r_rows)
    for idx, rec in enumerate(changes.to_dict(orient="records"), start=1):
        row_id, col = str(rec.get("source_row", "")).strip(), str(rec.get("column", ""))
        if col not in renamed.columns and col not in cleaned.columns and col != "other_emails":
            col = "(unknown)"
        if not row_id.isdecimal():
            problems.append(f"Changes entry {idx}: 'source_row' is missing or not a row number.")
        elif row_id not in allowed_rows:
            problems.append(f"Row {row_id}, column '{col}': change entry not in cleaned or review.")
        else:
            change_map[(row_id, col)].append(str(rec.get("new_value", "")))

    # 4. Cleaned/review differences from input must have a matching change entry.
    for label, frame in (("cleaned", cleaned), ("review", review)):
        for rec in frame.to_dict(orient="records"):
            row_id = str(rec.get(ROW, "")).strip()
            if row_id not in input_map:
                continue
            orig = input_map[row_id]
            for col in check_cols:
                if col not in rec:
                    problems.append(f"Row {row_id}, column '{col}': missing from {label} file.")
                    continue
                orig_val = "" if pd.isna(orig[col]) else str(orig[col])
                out_val = str(rec[col])
                shape = shapes.get(col, PLAIN_NUMBER)
                if not _same_value(orig_val, out_val, shape):
                    recorded = change_map.get((row_id, col), [])
                    if not recorded:
                        problems.append(f"Row {row_id}, column '{col}': changed in {label} without change entry.")
                    elif not any(_same_value(val, out_val, shape) for val in recorded):
                        problems.append(f"Row {row_id}, column '{col}': change entry new_value differs from {label}.")

    return problems


def main(argv=None):
    """CLI entry point: exit 0 only when no problems are found."""
    parser = argparse.ArgumentParser(description="Verify a RowMend run folder against its input.")
    parser.add_argument("input_file", help="Path to the original input file.")
    parser.add_argument("run_folder", help="Path to the completed run folder.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--client", help="Client name in clients/<name>.json.")
    group.add_argument("--settings", help="Path to a settings JSON file.")
    args = parser.parse_args(argv)
    try:
        settings = (load_client(args.client) if args.client
                    else json.loads(Path(args.settings).read_text(encoding="utf-8-sig")))
        problems = check_run(args.input_file, settings, args.run_folder)
    except (CleanerError, OSError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:  # a damaged or re-saved file; no file content is shown
        print(f"Error: could not read a file ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print("\n".join([*problems, f"Found {len(problems)} problem(s)."]) if problems else "OK: no problems found.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
