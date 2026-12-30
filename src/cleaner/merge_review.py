"""Write a side-by-side merge_review.csv for a completed cleaning run.

Usage:
    python -m cleaner.merge_review <run_folder>
"""

import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

from cleaner.constants import REASON, ROW
from cleaner.errors import CleanerError
from cleaner.rules.unicode import words_only

MERGED_RE = re.compile(r"Merged into row (\d+)")
# Safe signed numbers (e.g. -12.50) or phone-like text (e.g. +1 (555) 123-4567).
SAFE_NUM_OR_PHONE = re.compile(r"[+-](?:\d+(?:[.,]\d+)?|\s*\d[\d\s().\-]*(?:;ext=\d+)?)\Z")
CSV_ENCODING = "utf-8-sig"
OUTPUT_NAME = "merge_review.csv"


def _find_one(folder, pattern):
    """Return the single file matching pattern in folder, or raise CleanerError."""
    matches = sorted(p for p in folder.glob(pattern) if p.is_file() and p.name != "merge_review.csv")
    if len(matches) != 1:
        raise CleanerError(
            f"Expected exactly 1 file matching '{pattern}' in '{folder}', found {len(matches)}."
        )
    return matches[0]


def _read_csv(path):
    """Read a CSV file strictly as text so values are not altered."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding=CSV_ENCODING)


def _compare_key(value):
    """Normalize a value for diffing: ignore case, spaces, and punctuation."""
    return "".join(words_only(str(value).casefold()).split())


def _safe_cell(value):
    """Protect against spreadsheet formula injection with a leading apostrophe."""
    text = str(value)
    if not text:
        return ""
    if text[0] in ("=", "@", "\t"):
        return "'" + text
    if text[0] in ("+", "-") and not SAFE_NUM_OR_PHONE.match(text):
        return "'" + text
    return text


def _row_sort_key(source_row):
    """Sort _source_row numerically when possible."""
    text = str(source_row).strip()
    return (0, int(text), "") if text.isdigit() else (1, 0, text)


def _resolve_target(row_id, parent_map):
    """Follow merge chains (A -> B -> C) to the final kept row, guarding against cycles."""
    seen = {row_id}
    current = parent_map[row_id]
    while current in parent_map and current not in seen:
        seen.add(current)
        current = parent_map[current]
    return current


def _index_rows(frame):
    """Build a mapping from _source_row text to row dict."""
    if ROW not in frame.columns:
        return {}
    return {
        str(rec[ROW]).strip(): rec
        for rec in frame.to_dict(orient="records")
        if str(rec[ROW]).strip()
    }


def _data_columns(frames):
    """Collect data column names in order (excluding columns starting with '_')."""
    cols, seen = [], set()
    for frame in frames:
        for col in frame.columns:
            if not col.startswith("_") and col not in seen:
                seen.add(col)
                cols.append(col)
    return cols


def build_merge_review(run_folder):
    """Create <run_folder>/merge_review.csv and return (output_path, group_count, row_count)."""
    folder = Path(run_folder)
    if not folder.exists() or not folder.is_dir():
        raise CleanerError(f"Run folder does not exist or is not a folder: {folder}")

    cleaned = _read_csv(_find_one(folder, "*_cleaned.csv"))
    review = _read_csv(_find_one(folder, "*_review.csv"))
    errors = _read_csv(_find_one(folder, "*_errors.csv"))

    data_cols = _data_columns((cleaned, review, errors))
    # A file column must not share a name with ours, or "decision" would be read from the client data.
    own = ("group", "role", "found_in", "differs", "decision")
    headers = [_safe_cell(f"{c} (file)" if c.strip().casefold() in own else c) for c in data_cols]
    out_cols = ["group", "role", "found_in", ROW, *headers, "differs", "decision"]
    cleaned_map, review_map, errors_map = _index_rows(cleaned), _index_rows(review), _index_rows(errors)

    # Identify every error row folded into another row.
    parent_map = {}
    if REASON in errors.columns:
        for src, rec in errors_map.items():
            match = MERGED_RE.search(rec.get(REASON, ""))
            if match:
                parent_map[src] = match.group(1)

    groups = defaultdict(list)
    for src in parent_map:
        groups[_resolve_target(src, parent_map)].append(src)

    out_path = folder / OUTPUT_NAME
    group_count = row_count = 0

    with out_path.open("w", encoding=CSV_ENCODING, newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(out_cols)
        for group_num, kept_id in enumerate(sorted(groups, key=_row_sort_key), start=1):
            group_count += 1
            if kept_id in cleaned_map:
                kept_rec, found_in, note = cleaned_map[kept_id], "cleaned", ""
            elif kept_id in review_map:
                kept_rec, found_in, note = review_map[kept_id], "review", ""
            elif kept_id in errors_map:
                kept_rec, found_in, note = errors_map[kept_id], "errors", "kept row was rejected"
            else:
                kept_rec, found_in, note = {ROW: kept_id}, "", "kept row not found"

            writer.writerow([
                str(group_num), "kept", found_in, _safe_cell(kept_id),
                *[_safe_cell(kept_rec.get(col, "")) for col in data_cols],
                _safe_cell(note), "",
            ])
            row_count += 1

            for rem_id in sorted(groups[kept_id], key=_row_sort_key):
                rem_rec = errors_map[rem_id]
                diff_cols = [
                    col for col in data_cols if col in rem_rec
                    and _compare_key(rem_rec[col]) != _compare_key(kept_rec.get(col, ""))
                ]
                writer.writerow([
                    str(group_num), "removed", "errors", _safe_cell(rem_id),
                    *[_safe_cell(rem_rec.get(col, "")) for col in data_cols],
                    _safe_cell(", ".join(diff_cols)), "",
                ])
                row_count += 1

            writer.writerow([])  # one empty line between groups

    return out_path, group_count, row_count


def main(argv=None):
    """Command-line entry point: print only counts and the output path."""
    parser = argparse.ArgumentParser(
        description="Build a side-by-side merge_review.csv for a RowMend run folder."
    )
    parser.add_argument("run_folder", help="Path to the completed run folder.")
    args = parser.parse_args(argv)
    try:
        out_path, group_count, row_count = build_merge_review(args.run_folder)
    except CleanerError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:  # open in Excel, damaged file ... no file content is shown
        print(f"Error: could not read or write a run file ({type(exc).__name__}). Close Excel and try again.",
              file=sys.stderr)
        return 1

    out_path = out_path.resolve()  # a full path is easy to find
    if group_count == 0:
        print(f"No merges found. Wrote header only (0 groups, 0 rows) to: {out_path}")
    else:
        print(f"Wrote {group_count} group(s), {row_count} row(s) to: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
