# Business Data Cleaning & Processing

A Python-based data cleaning and processing project demonstrating practical techniques for improving the quality, consistency, and reliability of customer and inventory datasets.

The project focuses on identifying duplicate records, handling missing and invalid values, validating data, standardizing inconsistent entries, and generating organized output files.

## Project Overview

Business datasets often contain incomplete, duplicated, inconsistent, or invalid information. These issues can affect data accuracy and make further processing difficult.

This project demonstrates how Python can be used to inspect, clean, validate, and organize structured business data.

It currently includes two practical data-cleaning exercises:

- **Customer Data Cleaning:** Processing customer records and identifying common data-quality issues.
- **Inventory Data Cleaning:** Cleaning inventory records and identifying inconsistencies in inventory information.

Both exercises were developed as practical portfolio projects to demonstrate Python-based data processing skills.

## Project Components

### 1. Customer Data Cleaning

A practical exercise involving a customer dataset containing 200 records.

**Tasks performed:**
- Inspecting customer records.
- Identifying duplicate records.
- Detecting missing and invalid values.
- Validating customer information.
- Standardizing inconsistent entries.
- Separating records requiring further review.
- Generating organized output files.

### 2. Inventory Data Cleaning

A practical exercise involving an inventory dataset containing 120 records.

**Tasks performed:**
- Inspecting inventory records.
- Identifying duplicate records.
- Detecting missing and invalid values.
- Validating inventory information.
- Standardizing inconsistent entries.
- Flagging records requiring further review.
- Generating cleaned and organized output files.

**Settings for messier inventory files** (all optional, added to a client's settings file):

| Where | Setting | What it does |
|---|---|---|
| a column | `"strip_time": true` | a date with a time (`2024-07-13 14:08:02`) is read as a date |
| a column | `"date_formats": ["%d.%m.%Y", "%b %d, %Y"]` | more date styles, e.g. `02.11.2024`, `Jul 16, 2024` |
| a number column | `"units": ["pc", "pcs", "nos"]` | `25 pcs` is read as `25` |
| a text column | `"canonical": [...]` or `"auto"` | a spelling variant (`Accessory`, `Delta Suply`) is changed to the closest correct value; two equally close values are left alone |
| `inventory` | `"standardise_names": true` | a product name is changed to the usual name of its SKU (capitals, spaces, small spelling mistakes) |
| `inventory` | `"fill_sku_majority": true` | with `fill_sku`, a missing SKU is filled when most records with that name use one SKU |
| `inventory` | `"sku_name_check": "review"` | a SKU that does not belong to the product name goes to review and is not counted |
| `inventory` | `"outlier_ratio": 4` | a quantity or price 4 or more times bigger than the product's usual one (an extra zero) goes to review |
| `inventory` | `"duplicate_entries": "count_once"` | a repeated record (same product, date, quantity, price) is counted only once |

Every automatic change is written to the change log, one line per cell.

### 3. Sales Order Cleaning

A 10,000-line e-commerce order export (24 columns, Bangladeshi context) with dates in many styles, phone variants, discount percentages, Excel errors, wrong totals, contradicting statuses, re-exported orders and test orders.

**Settings for order files** (all optional; a full example is in `samples/projects/sales/settings.json`; every setting is listed in `docs/SETTINGS.md`):

| Where | Setting | What it does |
|---|---|---|
| a column | `"phone": "bd"` | `+8801712345678`, `8801...`, `1712345678`, `.0`, Bangla digits become `01712345678`; anything that is not a Bangladeshi mobile goes to review |
| a column | `"id_format": {"prefix": "ORD-", "digits": 6}` | `ord 123`, `101116` become `ORD-000123`, `ORD-101116` |
| a column | `"pattern": "regex"` | the whole value must match, otherwise it is invalid |
| a column | `"keep_time": true` | the time of day is kept (`2025-03-15 14:30:00`); 12-hour `02:30 PM` is understood |
| a date column | `"excel_dates": true` | Excel serial numbers (`45672`) become dates |
| a number column | `"integer_if_whole": true` | `1500.0` is written `1500` |
| a number column | `"percent_of": {"columns": ["quantity", "unit_price"], "fractions": true}` | a discount written `10%`, `10 percent` or `0.1` becomes the amount |
| a number column | `"default": "0"`, `"null_words": ["nil"]` | an empty cell or its own empty-words get a default value |
| a number column | `"words": true`, `1.25k` | `two` and `1.25k` are read as numbers |
| an email column | `"email_domains": ["gmail.com"]` | `gmial.com` becomes `gmail.com` |
| top level | `"reference": {...}` | a price list: fills a missing SKU from the product name, fills empty cells, checks price and name against the list, flags unknown SKUs; its names also become the canonical spellings |
| top level | `"checks": [...]` | row rules: `calc` (line total = quantity x price ...), `date_order`, `date_range`, `conditional` (if status is Delivered then courier and delivery date must be filled), `group_same` (lines of one order or one phone must agree; `"all_rows": true` flags every line), `match` (test orders) |
| top level | `"summary": "orders"` + `"orders": {...}` | adds Sales KPIs, Sales by month / channel / category, Top cities, Top products and Orders by status, from cleaned rows only |

## Real-world files it can handle

| Problem in the client's file | What the program does |
|---|---|
| Semicolon, tab or pipe instead of comma; UTF-16, Windows-1252 text | Detected automatically and reported in the notes |
| Title lines above the table, a `Total` row at the bottom, merged cells, two-line headers | `"read": {"header_row": "auto", "drop_total_rows": true}` (merged cells are filled automatically) |
| Several Excel sheets, JSON / JSONL, a SQLite table | `--sheet all` stacks the sheets; `.json`, `.jsonl` and `.db` files are read directly |
| One file per month or branch | `--also feb.csv --also mar.csv` stacks them and adds `_source_file` and `_file_row` |
| 03/04/2025: day first or month first? | `"date_order": "auto"` decides from the column (a 25 can only be a day) and says when it cannot know |
| Hidden characters, smart quotes, full-width digits, garbled text (`Ã©`, `à¦¬`) | `"unicode_cleanup": true`, `"read": {"fix_mojibake": true}` |
| The same person written differently ("Md. Rahim Uddin" / "Rahim Uddinn") | `"duplicate_groups": [{"columns": ["name"], "similar": 0.85, "same_any": ["phone", "email"]}]` |
| District and division hidden in an address, first name inside a full name | `"derive"` rules (`bd_location`, `split`, `extract`, `concat`, `date_parts`) |
| Phones from many countries (`(415) 555-2671`, `020 7946 0958`, `+49 30 123456`) | `"phone": "intl", "country_column": "country"` writes them as `+14155552671` (needs the `phonenumbers` package: `pip install -r requirements.txt`) |
| Country written as `USA`, `U.S.`, `Deutschland`, `uk`; states `california`; ZIP / postcode `sw1a1aa`, `2134` | `"country": "iso2"`, `"state": "abbr"`, `"postal_code": true` (with `country_column`) |
| `ACME INC.`, `Acme Incorporated`, `acme inc` (and `GmbH`, `Pty Ltd`, `S.A.` ...) | `"company": true, "company_group": true`: one spelling per company |
| `info@`, throw-away addresses, `gmial.com`, `www.` / `utm_` in web addresses, `MS. JANE`, `HEAD OF IT` | `"role_email"`, `"disposable_email"`, `"email_typos"`, `"url": "https"`, `"strip_titles"`, `"case": "name"` / `"job_title"` |
| The same lead entered twice, with different details | `"duplicate_groups": [{"columns": ["full_name"], "similar": 0.85, "same_any": ["email", "phone"], "action": "merge"}]` keeps one record, fills its gaps, sends real conflicts to review |
| A new client file nobody has looked at yet | `python clean_csv.py file.csv --profile` writes a problem report and a first settings file |

Every setting is listed in `docs/SETTINGS.md`. A typo in a setting name is reported with a suggestion.
Practice files: `samples/projects/contacts/` and the international `samples/projects/leads/`.

## Project Structure

```
clean_csv.py        command line          app.py     click form (streamlit)
src/cleaner/        the program, one module per job (settings, io, rules, checks, reports, pipeline)
tests/              automated tests, including golden tests on the sample projects
samples/projects/   customers, inventory, sales, contacts, leads: messy input, settings and the expected output
clients/            one settings file per client
docs/               SETTINGS.md (every setting) and STRUCTURE.md (how it fits together)
```

## How to Run

```
pip install -r requirements.txt
python -m streamlit run app.py                       # the form
python clean_csv.py data.csv --client rahim          # command line, uses clients/rahim.json
pip install -r requirements-dev.txt && python -m pytest -q    # the tests
```

## Data Cleaning Workflow

The general processing workflow includes:

1. **Data Inspection** – Examine the input dataset and understand its structure.
2. **Issue Identification** – Identify missing values, duplicates, invalid entries, and inconsistencies.
3. **Data Validation** – Apply validation rules to evaluate record quality.
4. **Data Cleaning** – Correct or standardize values where appropriate.
5. **Error Separation** – Separate records that require further review.
6. **Output Generation** – Generate organized output files for further use.

## Technologies & Tools

- **Python** – Core programming language.
- **pandas, numpy, openpyxl** – Reading, cleaning and writing CSV and Excel files.
- **Streamlit** – The click form for non-programmers.
- **pytest and GitHub Actions** – Automated tests on every push.
- **File Handling** – Managing input and output files.
- **Data Validation** – Checking records against defined rules.
- **Exception Handling** – Handling unexpected processing errors.

## Project Results

The project currently includes three dataset-processing exercises.

| Dataset | Original Records | Processing Focus |
|---|---:|---|
| Customer Data | 200 | Customer data cleaning and validation |
| Inventory Data | 120 | Inventory data cleaning and validation |
| Sales Orders | 10,295 | Order cleaning, total and status checks, sales report |

Detailed processing statistics and before-and-after examples will be provided with the corresponding project reports.

## Project Status

**Status: Practical Exercises Completed | Further Development Planned**

The customer and inventory data-cleaning exercises have been completed.

Further development will focus on:

- Building a reusable CSV cleaning workflow.
- Improving configurable validation rules.
- Enhancing error reporting.
- Adding automated tests.
- Improving processing summaries.
- Supporting additional dataset formats.

## Future Improvements

Planned improvements include:

- Reusable data-cleaning functions.
- Configurable validation rules.
- Improved exception handling.
- Automated processing reports.
- Additional testing and documentation.
- Support for different types of business datasets.

## About Me

**Moynul Islam**  
Python Developer | Data Cleaning & Processing

I focus on using Python to clean, validate, process, and organize structured datasets.

I'm continuously developing practical solutions through hands-on projects and improving my Python development skills.

## Connect With Me

- **Fiverr:** https://www.fiverr.com/s/wbDGjjv
- **GitHub:** https://github.com/im-moynulislam

---

*Clean Data. Organized Results. Reliable Processing.*
