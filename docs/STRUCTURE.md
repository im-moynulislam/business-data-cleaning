# How the program is put together

```
clean_csv.py            the command line (starts src/cleaner/cli.py; old commands still work)
app.py                  the click form (streamlit run app.py)
src/cleaner/
  api.py                every public name in one place (import cleaner.api as cc)
  paths.py              BASE_DIR and CLIENTS_DIR (tests change them)
  constants.py errors.py
  settings/             builtin.py (--type), load.py (clients/<name>.json), validate.py, schema.py
  io/                   readers.py (CSV, text, Excel, JSON, SQLite), sniff.py (encoding, separator),
                        merge.py (stack several files), writers.py (run folder, Excel report)
  columns.py            matching file columns to the settings
  rules/                what is done to ONE cell: numbers, phone, ids, dates, spelling, percent, email, unicode,
                        date_order.py (day-first or month-first), derive.py + bd_places.py (new columns),
                        column_rules.py (applies the column settings), changes.py (the change log),
                        international: intl_phone.py (phonenumbers), geo.py + country_data.py (countries, states, postal
                        codes), company.py (legal endings, one spelling per company), names.py (name / job title
                        capitals), web.py (URLs, LinkedIn), email_kinds.py (role, throw-away, domain typos)
  checks/               what is checked about a ROW or a GROUP of rows: validate.py, fuzzy.py (similar names), row_rules.py,
                        reference.py (price list), problems.py (reject / review / flag),
                        merge.py (fold repeated records into one, fill gaps, report conflicts)
  reports/              inventory.py (stock report), sales.py (revenue, orders report)
  profile.py            studies a file (--profile) and suggests a settings file
  profile_safety.py     keeps those suggestions safe and writes the "Please confirm" questions
  results.py            builds the cleaned / review / errors tables
  pipeline.py           clean_file: runs all of the above in order
  cli.py                the command line
  advisor.py            plain-language advice about a client file or a finished run
  merge_map.py          removed row -> kept row, row numbers only, for delivery
  io/other_formats.py   .xls, .xlsb, .ods, .zip and password-protected Excel files
  crm_job.py            runs a whole CRM job in one command
  crm_delivery.py       fills deliver/ after the owner's approval
  client_report.py      one-page report for the client
  report_categories.py  fixed categories, so the report shows no client values
  io/limits.py          refuses dangerous or oversized input files
  check_run.py          proves a finished run lost and invented nothing
  merge_review.py       side-by-side sheet for checking every merge by hand
  exports.py            import files for HubSpot and Salesforce (see EXPORTS.md)
  export_salesforce.py  Salesforce only: TRUE/FALSE checkboxes, state without country, --country
  export_map.py         suggests a column map for the export (see EXPORTS.md)
  consent_terms.py      unsubscribe and consent words in 8 languages, used by merge, export and advisor
  shopify/              Shopify updates: export_read.py (store export), supplier_read.py (supplier price/stock),
                        supplier_settings.py (saved supplier JSON settings), match.py (SKU matching),
                        safety.py (limits and approvals), stock.py (stock matching),
                        update_file.py (verified update CSVs), report.py (reports),
                        client_report.py (HTML summary), safe_errors.py (no cell values in errors), job.py (job runs and --approve), __main__.py (CLI)
  jobs.py               one private folder per client job
  job_delete.py         safe deletion that never follows links
tests/                  one file per topic, golden tests, structure tests
samples/                small files to try, samples/projects/* with expected outputs
clients/                one settings file per client (your own files are not uploaded)
docs/                   SETTINGS.md (made from schema.py) and this file
```

## The order of a run (pipeline.py)

1. read the file (encoding, separator, title lines, merged cells, sheets ... are handled in `io/`; what was
   noticed goes into the notes), match its columns to the settings (aliases)
2. `resolve_date_orders`, then `clean_cells`: the per-column rules, every change is logged
3. canonical spelling, reference list (price list), percent discounts, email domains, `derive` (new columns)
4. inventory fixes (only with an `inventory` section)
5. `validate_rows`: missing, invalid, duplicate, negative
6. reference checks, row rules (`checks`), inventory checks
7. `build_results`: cleaned / review / errors (reject beats review beats flag)
8. summary and reports, then the files are written, and rows in = cleaned + review + rejected is checked

## How to add something

| You want | Do this |
|---|---|
| a new rule for one cell (say a new phone style) | change the file in `rules/`, add a test in `tests/test_rules.py` |
| a new column setting | read it in `rules/column_rules.py` or `checks/validate.py`, validate it in `settings/validate.py`, **describe it in `settings/schema.py`**, then `python -m cleaner.settings.schema > docs/SETTINGS.md` |
| a new row rule type | `checks/row_rules.py` (and `CHECK_TYPES`), validate in `settings/validate.py`, describe in `schema.py` |
| a new report | a new file in `reports/`, called from `pipeline.py` |
| a new kind of input file | `io/readers.py` (return rows as `[(row number, [values])]`, the rest is shared) |

## The safety net

- `tests/test_golden.py` runs the three samples and compares every output file with `samples/projects/*/expected/`.
  If a test fails, the output of a real job would have changed. If you meant that, run
  `python tests/regenerate_golden.py`, read `git diff samples/projects`, and commit it with the change.
- `tests/test_settings_schema.py` fails if the code reads a setting that `schema.py` does not describe, or if `docs/SETTINGS.md` is old.
- `tests/test_structure.py` fails if a module is bigger than 700 lines (split it) or an old entry point stops working.

## Known next steps (not done yet, on purpose)

- A `RunContext` object instead of passing `rejects, reviews, flags` lists around: it changes many function signatures, so it is a step of its own.
- Rules and reports that register themselves, so `pipeline.py` does not have to list them.
- Faster cell cleaning for very large files (the cell loop in `rules/column_rules.py`).
