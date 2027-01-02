# Shopify Price & Stock Update Guide (Windows PowerShell)

This guide walks you through updating Shopify product prices and stock safely using RowMend on Windows PowerShell.

## 0. Open PowerShell in the project folder

You need Python 3.10 or newer. Open PowerShell, go to the folder that holds this project, and install what it needs (first time only):

```powershell
cd "C:\path\to\business-data-cleaning"
python -m pip install -r requirements.txt
$env:PYTHONPATH="src"
```

Keep this line in any new PowerShell window before running `python -m cleaner...`.

## 1. Create a private job folder

Always keep client files outside OneDrive, Dropbox, Google Drive, iCloud, and git folders.

```powershell
python -m cleaner.jobs new "Demo Shop"
```

This prints the path to your new job folder (for example `C:\Users\You\RowMendJobs\2027-01-02_demo_shop`). It has three subfolders: `input`, `output`, and `deliver`.

## 2. Export a fresh, unfiltered product CSV from Shopify

In Shopify Admin, go to **Products → Export**, choose **All products**, and download the CSV file. Do not open and re-save it in Excel (Excel can turn SKUs or barcodes into scientific notation like `2E+12` or drop leading zeros).

## 3. Add the export and supplier file to the job

```powershell
python -m cleaner.jobs add "C:\Users\You\RowMendJobs\2027-01-02_demo_shop" "export.csv" "supplier.xlsx"
```

This copies both files into `input/` and saves their SHA-256 fingerprints in `job.json`.

## 4. Save supplier settings (first time only)

Run once with your supplier's column names to save a reusable settings file. `--price-column` must be the column with **your new selling price**, not what you pay the supplier. Both the settings and this trial output stay inside the job folder, never in the project folder.

```powershell
python -m cleaner.shopify --export "C:\Users\You\RowMendJobs\2027-01-02_demo_shop\input\export.csv" `
  --supplier "C:\Users\You\RowMendJobs\2027-01-02_demo_shop\input\supplier.xlsx" `
  --sku-column "Code" --price-column "Price" `
  --save-supplier-settings "C:\Users\You\RowMendJobs\2027-01-02_demo_shop\supplier_settings.json" `
  --out "C:\Users\You\RowMendJobs\2027-01-02_demo_shop\output"
```

Add `--stock-column "Qty"` if you also want to update stock. (Use `--plus-means-minimum` only if `10+` truly means `10`, and `--in-stock-quantity N` only if `in stock` truly means `N`.)

## 5. Run the Shopify job

```powershell
python -m cleaner.shopify --job "C:\Users\You\RowMendJobs\2027-01-02_demo_shop" `
  --export "export.csv" `
  --supplier "supplier.xlsx" `
  --supplier-settings "C:\Users\You\RowMendJobs\2027-01-02_demo_shop\supplier_settings.json"
```

Watch the printed steps: each step reports `OK` or `FAILED` with counts only. No product data is printed.

## 6. Review the output files

Open the newest folder inside the job's `output\shopify\`:

- `price_update.csv` — upload this to Shopify (only created when there are price changes).
- `stock_update.csv` — separate file for stock (only created with `--stock-column` and when stock changed).
- `differences.csv` — every store variant plus unmatched supplier SKUs, with status and reasons.
- `held_changes.csv` — risky price changes (over `--max-change` percent, from `0`, or below `Cost per item`).
- `rejected.csv` — supplier rows that could not be used.
- `skipped_rows.csv` — category or note rows that were skipped.
- `client_report.html` — plain-English summary with counts only (no product data).

If you want to approve a held change, open `held_changes.csv`, type `yes` in the `approve` column for the rows you confirm, save it, and run Step 5 again with `--approvals "path\to\held_changes.csv"`. Excel can remove leading zeros from SKUs; such rows then no longer match and stay held, so edit the file in Notepad if your SKUs start with `0`.

## 7. Approve and fill `deliver/`

When everything looks right and the input files have not changed:

```powershell
python -m cleaner.shopify --job "C:\Users\You\RowMendJobs\2027-01-02_demo_shop" --approve
```

This checks the fingerprints and copies the verified files into `deliver\`, ending with `deliver: OK`.

## 8. Import into Shopify safely

1. Back up your store with a fresh, unfiltered product export.
2. Test about **10 products** first (best in a test store). To make the test file, copy the update file, then keep the header line and **all rows of each product** you test. Rows of one product share the same `Handle`. **Never leave out some variants of a product: Shopify deletes the missing ones.**
3. In Shopify Admin, go to **Products → Import**, select `deliver\price_update.csv`, and check **Overwrite products with matching handles**.
4. If updating stock, import `deliver\stock_update.csv` without delay: sales made after the export are overwritten. Stock updates apply to **one location only**.
5. Check a sample of updated products in Shopify after the import finishes.
