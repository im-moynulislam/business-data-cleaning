# E-commerce work: read this first

RowMend cleans data files (Python package `cleaner`, in `src/cleaner`). The CRM part is finished. We now add Shopify product updates.

## Goal (version 1)
Input: the store's Shopify product export and a supplier file. Output: a safe update file for price and stock of existing products, a difference report (new, changed, missing; old and new price and stock) and rejected rows.
Not in version 1: orders, customers, WooCommerce, several locations, descriptions, images, creating products.

## Already exists: use it, do not rebuild it
| Need | Where |
|---|---|
| Read CSV, Excel and other files; find the header row; all sheets | `io/readers.py` (`read_table`, `find_header`, `read_all_sheets`), `io/other_formats.py` |
| File size and safety limits | `io/limits.py` |
| New run folder, Excel report | `io/writers.py` (`new_run_folder`, `write_excel_report`) |
| Cleaning with settings, review and error files | `pipeline.py` (`clean_file`), `settings/` |
| Numbers, units, rounding | `rules/numbers.py` |
| ID and SKU formats | `rules/ids.py` |
| Change log | `rules/changes.py` (`merge_changes`) |
| Stock report with SKU checks | `reports/inventory.py` |
| Orders report | `reports/sales.py` |
| Job folders, approval flow, client report | `jobs.py`, `crm_job.py`, `client_report.py` (follow their pattern) |
| Errors shown to the user | `errors.py` (`CleanerError`) |

Search these before writing a new function.

## Rules
- Put e-commerce code in new files. Change a shared or CRM file only if the task lists it; otherwise stop and say why.
- Read only what the task needs.
- SKUs and barcodes are text. Use exact decimals for money, never floats.
- Never guess a price or stock. Never delete a product. Never auto-merge products.
- In Shopify imports with overwrite on, a blank cell can erase a stored value. Include only intended columns and the ones Shopify needs to identify the row.
- Take column names from the store's own export.
- No client data in the repository, logs or error messages. Tests use made-up data.
- Write a failing test first. All tests must pass: `python -m pytest -q` (set `PYTHONPATH=src`).

## Proven in a real store (development store, 1 Jan 2027)
- Updating one variant alone **deleted the other variants**. An update file must hold every variant of each product it touches, taken from a fresh, unfiltered export.
- A blank cell in an included column erased the stored value (compare-at price).
- Columns left out of the file stayed unchanged.
- A price file with these columns worked and kept stock and barcodes: `Handle, Title, Option1 Name, Option1 Value, Variant SKU, Variant Price`.
- The export uses names such as `Handle`, `Variant SKU`, `Variant Price`, `Variant Inventory Qty`, `Variant Barcodes`. Write these names back. Shopify's blank template uses other names (`URL handle`, `Price`).
- In the export, `Title` and `Option1 Name` are filled only on a product's first row.
- Sample export: `samples/shopify/export_before.csv` (25 products, 30 variants, made-up data).
