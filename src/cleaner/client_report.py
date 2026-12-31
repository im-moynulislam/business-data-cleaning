"""Build a private, printable one-page HTML report for a completed RowMend run.

Usage:
    python -m cleaner.client_report <run_folder> [--name "Client name"]
"""

import argparse, html, re, sys
from collections import Counter
from datetime import date
from pathlib import Path
import pandas as pd
from cleaner.constants import EMAIL_PATTERN, FLAGS, REASON, REVIEW
from cleaner.errors import CleanerError
from cleaner.report_categories import MERGED_INTO_RE, categorise_text, is_email_column, shown_names

CSV_ENCODING = "utf-8-sig"
MANY_REASONS = ("One row can have more than one reason, so the counts can add up to more than "
                "the number of rows.")


def _find_one(folder, pattern):
    """Return the single file matching pattern in folder, or raise CleanerError."""
    matches = sorted(p for p in folder.glob(pattern) if p.is_file() and p.name != "merge_review.csv")
    if len(matches) != 1:
        raise CleanerError(f"Expected 1 file matching '{pattern}' in '{folder}', found {len(matches)}.")
    return matches[0]


def _read_csv(path):
    """Read a run CSV strictly as text using UTF-8 with BOM."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding=CSV_ENCODING)


def _count_categories(series, split_semi=False):
    """Count rows per privacy-safe category: a row counts once, however many columns differ."""
    counts = Counter()
    for raw in series:
        parts = str(raw).split("; ") if split_semi else (str(raw),)
        counts.update({categorise_text(part) for part in parts} - {""})
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def _table_rows(items, empty_text):
    """Render two-column escaped HTML table rows for (label, count) pairs."""
    if not items:
        return f'<tr><td colspan="2" class="muted">{html.escape(empty_text)}</td></tr>'
    return "\n".join(
        f'<tr><td>{html.escape(str(label), quote=True)}</td><td class="num">{int(count):,}</td></tr>'
        for label, count in items
    )


def _many_reasons_note(items, rows):
    """The explanation under a table, only when its counts really add up to more than its rows."""
    if sum(count for _, count in items) <= rows:
        return ""
    return f'<p class="muted" style="font-size:12px;margin:4px 0 0">{html.escape(MANY_REASONS)}</p>'


def _has_email_column(tables):
    """True if a data column is named like an email column, or mostly holds email addresses.
    Values are only tested here; none of them goes into the report."""
    for table in tables:
        for column in table.columns:
            if str(column).startswith("_"):
                continue
            if is_email_column(column):
                return True
            filled = [v.strip() for v in table[column] if v.strip()]
            if filled and 2 * sum(bool(re.match(EMAIL_PATTERN, v)) for v in filled) > len(filled):
                return True
    return False


def _safe_int(value, fallback):
    """Parse an integer from summary CSV text or return fallback."""
    try:
        return int(str(value).strip())
    except ValueError:
        return fallback


def _render_html(stats):
    """Return a self-contained, printable HTML page with no scripts or links."""
    e = lambda v: html.escape(str(v), quote=True)
    c, r, err, total = stats["cleaned"], stats["review"], stats["rejected"], stats["rows_read"]
    adds_up = "matches" if (c + r + err == total) else "does not match"
    flags_block = (
        f'<div><h2>Flags in cleaned rows</h2><table><tr><th>Flag</th><th class="num">Count</th></tr>'
        f'{_table_rows(stats["flag_reasons"], "No flags recorded.")}</table></div>'
        if stats["flag_reasons"] else ""
    )
    mailbox_note = ("A correctly written email address does not prove that the mailbox exists or can receive mail. "
                    if stats["has_email"] else "")
    return (
        f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">\n'
        f'<title>Data Cleaning Summary — {e(stats["client_name"])}</title>\n<style>'
        'body{font-family:system-ui,-apple-system,sans-serif;color:#1f2933;margin:0;padding:24px;background:#fff;line-height:1.45}'
        '.page{max-width:820px;margin:0 auto}h1{font-size:24px;margin:0 0 4px}'
        'h2{font-size:15px;margin:20px 0 8px;border-bottom:1px solid #d9e2ec;padding-bottom:4px}'
        '.meta{color:#52606d;font-size:13px;margin-bottom:16px}'
        '.grid{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin-bottom:8px}'
        '.card{border:1px solid #d9e2ec;border-radius:6px;padding:10px}'
        '.card .k{font-size:11px;color:#52606d;text-transform:uppercase}.card .v{font-size:22px;font-weight:600}'
        '.sum{font-size:13px;background:#f0f4f8;padding:8px 12px;border-radius:6px;margin-bottom:14px}'
        '.cols{display:grid;grid-template-columns:1fr 1fr;gap:16px}'
        'table{width:100%;border-collapse:collapse;font-size:13px}'
        'th,td{text-align:left;padding:5px 6px;border-bottom:1px solid #e4e7eb}'
        '.num{text-align:right;font-variant-numeric:tabular-nums}.muted{color:#7b8794;font-style:italic}'
        '.note{margin-top:18px;padding:10px 12px;border-left:3px solid #334e68;background:#f8fafc;font-size:13px}'
        '@media print{body{padding:0}.page{max-width:none}h2{break-after:avoid}table,.note{break-inside:avoid}}'
        '</style></head><body><div class="page">'
        f'<h1>Data Cleaning Summary</h1>'
        f'<div class="meta">Client: <strong>{e(stats["client_name"])}</strong> | Date: {e(stats["report_date"])}</div>'
        f'<div class="grid">'
        f'<div class="card"><div class="k">Rows received</div><div class="v">{total:,}</div></div>'
        f'<div class="card"><div class="k">Clean</div><div class="v">{c:,}</div></div>'
        f'<div class="card"><div class="k">To review</div><div class="v">{r:,}</div></div>'
        f'<div class="card"><div class="k">Rejected</div><div class="v">{err:,}</div></div>'
        f'<div class="card"><div class="k">Duplicates merged</div><div class="v">{stats["merged"]:,}</div></div></div>'
        f'<div class="sum">Row check: {c:,} clean + {r:,} to review + {err:,} rejected = {c + r + err:,} '
        f'({e(adds_up)} {total:,} rows received).</div>'
        f'<div class="cols"><div><h2>Changes per column</h2><table><tr><th>Column</th><th class="num">Changes</th></tr>'
        f'{_table_rows(stats["by_column"], "No changes recorded.")}</table></div>'
        f'<div><h2>Changes by type</h2><table><tr><th>Kind of change</th><th class="num">Count</th></tr>'
        f'{_table_rows(stats["by_action"], "No changes recorded.")}</table></div></div>'
        f'<div class="cols"><div><h2>Rows needing review</h2><table><tr><th>Reason</th><th class="num">Count</th></tr>'
        f'{_table_rows(stats["review_reasons"], "No rows need review.")}</table>'
        f'{_many_reasons_note(stats["review_reasons"], r)}</div>'
        f'<div><h2>Rejected rows</h2><table><tr><th>Reason</th><th class="num">Count</th></tr>'
        f'{_table_rows(stats["error_reasons"], "No rows were rejected.")}</table>'
        f'{_many_reasons_note(stats["error_reasons"], err)}</div></div>'
        f'{flags_block}'
        '<h2>What to do next</h2><ol style="font-size:13px;margin:6px 0 0;padding-left:20px">'
        '<li>Import the cleaned file into your CRM or database.</li>'
        '<li>Check the review file and decide whether to fix, keep, or drop each flagged row.</li>'
        '<li>Review the rejected file if you need to recover any records that could not be accepted.</li></ol>'
        '<div class="note"><strong>Privacy &amp; accuracy note:</strong> Missing or unclear values were never guessed. '
        f'{mailbox_note}'
        'Please check the review file carefully before importing those rows. This summary contains counts and fixed '
        'categories only—no client record values are included.</div></div></body></html>\n'
    )


def build_client_report(run_folder, client_name=None, report_date=None):
    """Read a completed run folder and write client_report.html inside it."""
    folder = Path(run_folder)
    if not folder.exists() or not folder.is_dir():
        raise CleanerError(f"Run folder does not exist or is not a folder: {folder}")
    cleaned, review = _read_csv(_find_one(folder, "*_cleaned.csv")), _read_csv(_find_one(folder, "*_review.csv"))
    errors, changes = _read_csv(_find_one(folder, "*_errors.csv")), _read_csv(_find_one(folder, "*_changes.csv"))
    summary = _read_csv(_find_one(folder, "*_summary.csv"))

    sum_count = len(cleaned) + len(review) + len(errors)
    rows_read = _safe_int(summary.iloc[0].get("Rows Read", ""), sum_count) if not summary.empty else sum_count
    fallback_name = summary.iloc[0].get("Client", "") if not summary.empty else ""
    merged = sum(1 for v in errors[REASON] if MERGED_INTO_RE.search(str(v))) if REASON in errors.columns else 0
    col_counts = Counter(str(v).strip() for v in changes["column"] if str(v).strip()) if "column" in changes.columns else Counter()
    names = shown_names(cleaned.columns)
    headerless = any(shown != name for name, shown in names.items())
    stats = {
        "client_name": (client_name or fallback_name or "Client").strip(),
        "report_date": report_date or date.today().isoformat(),
        "rows_read": rows_read, "cleaned": len(cleaned), "review": len(review), "rejected": len(errors), "merged": merged,
        "by_column": sorted(((names.get(c, "another column" if headerless else c), n)
                             for c, n in col_counts.items()), key=lambda x: (-x[1], x[0])),
        "by_action": _count_categories(changes["action"]) if "action" in changes.columns else [],
        "review_reasons": _count_categories(review[REVIEW], split_semi=True) if REVIEW in review.columns else [],
        "error_reasons": _count_categories(errors[REASON], split_semi=True) if REASON in errors.columns else [],
        "has_email": _has_email_column((cleaned, review, errors)),
        "flag_reasons": _count_categories(cleaned[FLAGS], split_semi=True) if FLAGS in cleaned.columns else [],
    }
    out_path = folder / "client_report.html"
    out_path.write_text(_render_html(stats), encoding="utf-8")
    return out_path


def main(argv=None):
    """CLI entry point: print only the output file path, never client values."""
    parser = argparse.ArgumentParser(description="Write a printable client_report.html for a RowMend run.")
    parser.add_argument("run_folder", help="Path to the completed run folder.")
    parser.add_argument("--name", dest="client_name", default=None, help="Client display name.")
    args = parser.parse_args(argv)
    try:
        out_path = build_client_report(args.run_folder, client_name=args.client_name)
    except (CleanerError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:  # a damaged or re-saved run file; no file content is shown
        print(f"Error: could not read a run file ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print(f"Wrote {out_path.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
