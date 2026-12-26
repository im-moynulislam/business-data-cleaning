# Project samples

Each folder is a small cut (the first rows) of the practice datasets used in the portfolio projects.

| Folder | Rows | What it shows |
|---|---:|---|
| `customers/` | 300 | dates, phones, emails, spellings, duplicates |
| `inventory/` | 300 | units, time in dates, canonical spelling, SKU and name checks, outliers |
| `sales/` | 400 | phones, ids, discounts, Excel dates and errors, price list, row rules, orders report (needs `price_list.csv` next to the input) |

In every folder: `input.csv` (messy), `settings.json` (the client's settings), `expected/` (the files the program must write).
The tests run each sample and compare the result with `expected/`, so a change that alters the output is noticed.
All data is made up for practice.
