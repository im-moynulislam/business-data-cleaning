"""Plain-English HTML client report for a Shopify price/stock update run.

Contains counts and next steps only: never SKUs, titles, handles or cell values.
Every dynamic string is HTML-escaped."""

from html import escape
from pathlib import Path


def _stat_row(label, value):
    return f"<tr><td>{escape(str(label))}</td><td class='num'>{escape(str(value))}</td></tr>"


def build_shopify_client_report(path, match_result, supplier, client_name="",
                                updated_file=None, stock_match=None, stock_file=None,
                                stock_rejected=0):
    """Write client_report.html with counts only and safe import steps."""
    path = Path(path)
    counts = match_result.counts
    title = f"Shopify Update Report — {client_name}" if client_name else "Shopify Update Report"

    rows = [
        _stat_row("Price changes ready to import", counts.get("changed", 0)),
        _stat_row("Products in price update file", len(match_result.changed_handles)),
        _stat_row("Held for approval (above limit or below cost)", counts.get("held", 0)),
        _stat_row("Approved changes applied", match_result.approved_count),
        _stat_row("Unchanged prices", counts.get("same", 0)),
        _stat_row("New supplier SKUs (not in store)", counts.get("new", 0)),
        _stat_row("Missing from supplier (kept unchanged)", counts.get("missing", 0)),
        _stat_row("Blocked variants", counts.get("blocked", 0)),
        _stat_row("Rejected supplier price rows", len(supplier.rejected)),
        _stat_row("Skipped category or note rows", len(supplier.skipped)),
    ]
    if stock_match is not None:
        sc = stock_match.counts
        rows.extend([
            _stat_row("Stock changes ready to import", sc.get("changed", 0)),
            _stat_row("Products in stock update file", len(stock_match.changed_handles)),
            _stat_row("Blocked stock variants", sc.get("blocked", 0)),
            _stat_row("Rejected supplier stock rows", stock_rejected),
        ])

    price_note = (
        "price_update.csv is ready to import."
        if updated_file is not None
        else "No price changes were found, so price_update.csv was not created."
    )
    stock_note = ""
    if stock_match is not None:
        stock_status = (
            "stock_update.csv is ready to import separately after the price file."
            if stock_file is not None
            else "No stock changes were found, so stock_update.csv was not created."
        )
        stock_note = (
            f"<p class='warn'>{escape(stock_status)} Sales made after the export will be "
            "overwritten, so export, run and import without delay. Stock files work for one "
            "location only.</p>"
        )

    held_note = ""
    if counts.get("held", 0) > 0:
        held_note = (
            "<p class='warn'>Some price changes were held in held_changes.csv because they "
            "exceed the safety limit, start from 0, or fall below cost. Review them and mark "
            "approve=yes only for changes you confirm, then run the job again with --approvals.</p>"
        )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{escape(title)}</title>
<style>
  body {{ font-family: system-ui, sans-serif; max-width: 720px; margin: 2rem auto; padding: 0 1rem; color: #1f2933; line-height: 1.5; }}
  h1 {{ font-size: 1.4rem; margin-bottom: 0.25rem; }}
  h2 {{ font-size: 1.1rem; margin-top: 1.5rem; }}
  table {{ width: 100%; border-collapse: collapse; margin: 1rem 0; }}
  td {{ padding: 0.45rem 0.6rem; border-bottom: 1px solid #d9e2ec; }}
  td.num {{ text-align: right; font-variant-numeric: tabular-nums; font-weight: 600; }}
  .warn {{ background: #fff4e5; border-left: 4px solid #d97706; padding: 0.7rem 0.9rem; }}
  ol {{ padding-left: 1.3rem; }}
  li {{ margin-bottom: 0.45rem; }}
</style>
</head>
<body>
<h1>{escape(title)}</h1>
<p>{escape(price_note)}</p>
{held_note}
{stock_note}
<h2>Summary counts</h2>
<table>
{"".join(rows)}
</table>
<h2>Next steps before importing into Shopify</h2>
<ol>
  <li>Back up your store by making a fresh, unfiltered product export in Shopify.</li>
  <li>Review differences.csv, rejected.csv and held_changes.csv.</li>
  <li>Test about 10 products first. Keep <strong>every variant row</strong> of each product you test: Shopify deletes variants that are left out.</li>
  <li>Import into Shopify with <strong>Overwrite products with matching handles</strong> checked, using the update file right after making your fresh export.</li>
  <li>Check a sample of updated prices, variants and quantities in Shopify after the import finishes.</li>
</ol>
</body>
</html>
"""
    path.write_text(html, encoding="utf-8")
    return path
