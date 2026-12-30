"""Write merge_map.csv for a completed RowMend run folder (row numbers only).

Usage:
    python -m cleaner.merge_map <run_folder>
"""

import argparse
import csv
import re
import sys
from pathlib import Path

from cleaner.constants import REASON, ROW
from cleaner.errors import CleanerError
from cleaner.merge_review import _find_one, _read_csv, _resolve_target, _row_sort_key

CSV_ENCODING = "utf-8-sig"
OUTPUT_NAME = "merge_map.csv"
COLUMNS = ("removed_source_row", "kept_source_row", "matched_on", "kept_in")
MERGED_RE = re.compile(r"Merged into row (\d+)(?:\s*\(same ([^)]*)\))?")


def build_merge_map(run_folder):
    """Create <run_folder>/merge_map.csv and return (output_path, row_count).

    Follows merge chains (A -> B -> C becomes A -> C). Writes row numbers and
    match labels only—never client cell values.
    """
    folder = Path(run_folder)
    if not folder.exists() or not folder.is_dir():
        raise CleanerError(f"Run folder does not exist or is not a folder: {folder}")

    cleaned = _read_csv(_find_one(folder, "*_cleaned.csv"))
    review = _read_csv(_find_one(folder, "*_review.csv"))
    errors = _read_csv(_find_one(folder, "*_errors.csv"))

    cleaned_rows = set(cleaned[ROW].str.strip()) if ROW in cleaned.columns else set()
    review_rows = set(review[ROW].str.strip()) if ROW in review.columns else set()

    parent_map = {}
    matched_map = {}
    if ROW in errors.columns and REASON in errors.columns:
        for src, reason in zip(errors[ROW], errors[REASON]):
            src_id = str(src).strip()
            match = MERGED_RE.search(str(reason))
            if src_id and match and src_id not in parent_map:
                parent_map[src_id] = match.group(1)
                matched_map[src_id] = (match.group(2) or "").strip()

    out_path = folder / OUTPUT_NAME
    rows = []
    for rem_id in sorted(parent_map, key=_row_sort_key):
        kept_id = _resolve_target(rem_id, parent_map)
        if kept_id in cleaned_rows:
            kept_in = "cleaned"
        elif kept_id in review_rows:
            kept_in = "review"
        else:
            kept_in = ""
        rows.append((rem_id, kept_id, matched_map[rem_id], kept_in))

    with out_path.open("w", encoding=CSV_ENCODING, newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        writer.writerows(rows)

    return out_path, len(rows)


def main(argv=None):
    """CLI entry point: print only counts and output path."""
    parser = argparse.ArgumentParser(
        description="Build merge_map.csv (row numbers only) for a RowMend run folder."
    )
    parser.add_argument("run_folder", help="Path to the completed run folder.")
    args = parser.parse_args(argv)
    try:
        out_path, count = build_merge_map(args.run_folder)
    except CleanerError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"Error: could not read or write a run file ({type(exc).__name__}). Close Excel and try again.",
              file=sys.stderr)
        return 1

    out_path = out_path.resolve()
    if count == 0:
        print(f"No merges found. Wrote header only (0 rows) to: {out_path}")
    else:
        print(f"Wrote {count} row(s) to: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
