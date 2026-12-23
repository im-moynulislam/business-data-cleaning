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
- **CSV Module** – Reading and writing structured CSV files.
- **File Handling** – Managing input and output files.
- **Data Validation** – Checking records against defined rules.
- **Exception Handling** – Handling unexpected processing errors.

## Project Results

The project currently includes two dataset-processing exercises.

| Dataset | Original Records | Processing Focus |
|---|---:|---|
| Customer Data | 200 | Customer data cleaning and validation |
| Inventory Data | 120 | Inventory data cleaning and validation |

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
