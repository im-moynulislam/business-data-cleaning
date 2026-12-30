# Rule-Based Advisor (`cleaner.advisor`)

`cleaner.advisor` gives short, numbered, plain-language advice for an input file or a completed RowMend run. It uses simple local rules only—**no AI, no network calls, and no file changes**.

## Commands

PowerShell (Windows):
```powershell
$env:PYTHONPATH = "src"
python -m cleaner.advisor file "path\to\client.csv"
python -m cleaner.advisor run "path\to\run_folder"
```

Linux / macOS:
```bash
export PYTHONPATH=src
python -m cleaner.advisor file "path/to/client.csv"
python -m cleaner.advisor run "path/to/run_folder"
```

## What It Checks

- **Before cleaning (`file`):** column roles that look like email, phone, date, country, name, or company; unsubscribe/consent columns to protect; warnings for files over 100,000 rows, mixed day/month dates, leading zeros, garbled text, and single-row or empty files; and settings to check.
- **After cleaning (`run`):** share of rows in review and rejected, the most common fixed reason categories, unchecked merge rows in `merge_review.csv`, and the next step before approving delivery.

## Privacy Guarantee

The advisor prints only column names, counts, percentages, and fixed wording/categories—never client cell values.
