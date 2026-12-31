# RowMend CRM Job Guide (Windows PowerShell)

Use this step-by-step guide to run one client CRM cleaning job safely from start to finish.

**Security rules before you start**
- Turn on **Windows disk encryption** (BitLocker or Device Encryption in Windows Settings).
- Keep all job folders **outside cloud-sync folders** (do not use OneDrive, Dropbox, Google Drive, or iCloud). `cleaner.jobs` blocks those folders and git repositories automatically.
- Never copy client data into chat tools, emails with unapproved recipients, or public folders.

## 1. Open PowerShell in the RowMend folder

```powershell
Set-Location "C:\path\to\business-data-cleaning-main"
$env:PYTHONPATH = "src"
```

Confirm you have a client settings file in `clients\<name>.json` (for example, `clients\acme.json`).

## 2. Create a private job folder

```powershell
python -m cleaner.jobs new "Acme"
```

This creates a dated folder under `C:\Users\<You>\RowMendJobs\YYYY-MM-DD_acme\` with three subfolders:
- `input\` — untouched copy of the client's original file
- `output\` — cleaning runs and reports
- `deliver\` — empty until you approve delivery

(Optional: pass `--root "C:\SafeJobs"` to use a different local folder outside cloud sync.)

## 3. Add the client's file (with integrity hash)

```powershell
python -m cleaner.jobs add "$HOME\RowMendJobs\2026-12-29_acme" "C:\path\to\client_leads.csv"
```

This copies the file into `input\` without changing or overwriting it, and records its size and SHA-256 hash in `job.json`.

To verify the input hash later:

```powershell
python -m cleaner.jobs check "$HOME\RowMendJobs\2026-12-29_acme"
```

### New kind of file? Get suggested settings first

```powershell
python -m cleaner "C:\path\to\client_leads.csv" --profile
```

Read `profile.md`, especially **Please confirm**, before you use `suggested_settings.json`:
- **Phone numbers with no clear country** get `"phone": true`. Only spaces, dashes, dots and brackets are removed; unclear values (extensions, two numbers) stay as written. Numbers are **not** checked, even though `"invalid": "flag"` is written there. Ask the client for the country, then use `"phone": "intl"` with `"default_country"`.
- **A suggested `"default_country"`** comes from the state, province or postal code columns, never from the phone digits. The reason is shown. Confirm it with the client.
- **Duplicate rules** from the profiler only send rows to review; nothing is merged.

## 4. Run the whole CRM job

```powershell
python -m cleaner.crm_job "$HOME\RowMendJobs\2026-12-29_acme" --client acme --target hubspot
```

Options found in `cleaner.crm_job`:
- `--client NAME`: settings file name in `clients\<name>.json`
- `--target hubspot|salesforce`: CRM export format
- `--country "Canada"`: Salesforce only; your country for rows that have none
- `--records contacts|companies`: use `companies` for a list of organisations with no person names (default `contacts`)
- `--map FILE`: optional JSON file overriding column mappings
- `--file NAME`: pick one file inside `input\` if there are multiple files

What this single command runs, in order:
1. `verify_inputs` — confirms every file added with `jobs add` still matches `job.json`
2. `select_input` — picks the single input file (or `--file`); it must have been added with `jobs add`
3. `clean_file` — cleans into `output\<run_folder>\`
4. `check_run` — verifies counts, original values in errors, and logged changes (**stops immediately if any problem is found**)
5. `merge_review` — writes `output\<run_folder>\merge_review.csv`
6. `export` — writes `export_<target>.csv` and `export_<target>_skipped.csv`
7. `client_report` — writes printable, privacy-safe `client_report.html`

Each step prints `OK` or `FAILED` with counts only—never client values. Nothing is copied to `deliver\` yet.

At the end, under **Your files**, the screen shows the full path of each file:
- **Rows to review** (`*_review.csv`): rows a person must check.
- **Merges to check** (`merge_review.csv`): rows that were joined together. It says `no merges, nothing to check` when there are none.
- **CRM import file**, **Rows left out of the import** and **Client report**.

### Importing into Salesforce

1. Run step 4 with `--target salesforce`. Do not import a HubSpot file into Salesforce: its columns show as Unmapped.
2. Import people as **Contacts** (default) and organisations as **Accounts** (`--records companies`).
3. Read what the screen says about each opt-out column: check that `block` or `consent` is what the client means.
4. If it says states were left empty, ask the client for the country. Only if you know it, run again with `--country "Canada"` (your country name). If your Salesforce uses a country list, spell it as the list does.
5. After the import, open 10 records in Salesforce and compare them with the import file.
6. Find one person who opted out and check that Salesforce shows them as opted out (the box is ticked). If it does not, stop and tell the client not to email or call from this import.

## Opening CSV files in Excel without damage

Do **not** double-click a CSV file, and do not use File → Open. Excel then changes values: a long phone number becomes `4.42E+11`, and leading zeros disappear. If you save, the damage stays in the file.

Open it like this (button names can differ a little between Excel versions):

1. Open Excel with a new blank workbook.
2. Click **Data** → **From Text/CSV**, choose the file and click **Import**.
3. Set **File Origin** to **65001: Unicode (UTF-8)** and **Delimiter** to **Comma**.
4. Click **Transform Data** (not Load).
5. On the right, under **Applied Steps**, delete **Changed Type** if it is there.
6. If the top row shows `Column1`, `Column2`, ..., click **Home** → **Use First Row as Headers**, then delete the new **Changed Type** step.
7. Click the first column heading, hold **Shift** and click the last one. Then click **Transform** → **Data Type** → **Text**.
8. Click **Home** → **Close & Load**.

**Never save over a CSV file.** To only look, close Excel and answer **Don't Save**. To keep your notes, use **Save As** with a new name, as an Excel Workbook (`.xlsx`), outside the run folder but inside the job folder.

The one exception is `merge_review.csv` (step 5), where you must save your decisions. Open it with the steps above, type only in the `decision` column, then **Save As** → **CSV UTF-8** over `merge_review.csv`.

### If the export fails or warns

`export: FAILED` means there is nothing to import, and the job cannot be approved. The screen shows a `python -m cleaner.export_map ...` command:

1. Run that command exactly as shown.
2. Open the new map file, check every pair, and replace any `""` with a CRM column name or `null`.
3. Run step 4 again, adding `--map "<the map file>"`. For a list of organisations, also add `--records companies`.

A `WARNING` about skipped rows (more than 20%) does not stop the job. Open `export_<target>_skipped.csv` and find out why before you approve.

## 5. Check `merge_review.csv`

Open `output\<run_folder>\merge_review.csv` using [the steps for CSV files](#opening-csv-files-in-excel-without-damage), with all columns as Text (close it after saving so it is not locked).

- Each duplicate group has a `kept` row and one or more `removed` rows, separated by a blank line.
- Check the `differs` column to see which values disagreed between rows.
- Type `correct` in the `decision` column of every non-blank row, after checking it.
- Save as **CSV UTF-8**. Do not edit any other file in the run folder, or approval is refused.
- If a merge is incorrect, write `wrong` (do not approve delivery until resolved).
- **Important:** `--approve` refuses to run if `merge_review.csv` has any non-blank row whose `decision` is not `correct`, or if the last run did not finish.

## 6. Check the review file and client report

1. Open `*_review.csv` (import it as Text, as shown above, and do not save over it) and read `_review_reason` for every row. Decide whether to leave it for the client to check or note questions for them.
2. Open `client_report.html` in a browser and confirm:
   - Row counts add up: `clean + to review + rejected = rows received`.
   - No client record values appear anywhere in the HTML.
   - You can print to PDF from the browser (`Ctrl+P` → Save as PDF) if the client wants a PDF copy.

## 7. Approve and fill `deliver\`

Only after checking `merge_review.csv`, `*_review.csv`, and `client_report.html`:

```powershell
python -m cleaner.crm_job "$HOME\RowMendJobs\2026-12-29_acme" --approve
```

This copies only these files into `deliver\`:
- `*_cleaned.csv`
- `*_review.csv`
- `*_errors.csv`
- `*_changes.csv`
- `export_*.csv` (and `export_*_skipped.csv`)
- `client_report.html`

It never copies `job.json`, the original input file, or `merge_review.csv`.

## 8. Send files to the client

Send only the approved files from `deliver\` (using the agreed secure delivery method). Do not send `input\`, `job.json`, or `merge_review.csv`.

## 9. Delete the job folder after the agreed retention period

First confirm the exact folder name:

```powershell
python -m cleaner.jobs list
```

If you made the job with `--root`, list it with the same `--root`.

Then delete it (you must type the folder name to confirm, or pass `--yes <folder_name>`):

```powershell
python -m cleaner.jobs delete "$HOME\RowMendJobs\2026-12-29_acme"
```

Note: normal deletion does not securely erase a disk; copies saved elsewhere are not touched.

## Common errors and what to do

- **`Refusing root inside cloud-sync folder` / `inside a git repository`**: Pass `--root` pointing to a plain local folder outside OneDrive/Dropbox/Google Drive/iCloud and outside any git repo.
- **`verify_inputs: FAILED`**: A file in `input\` was missing or altered after `add`. Do not proceed; re-confirm the original file with the client and start a new job folder.
- **`Expected 1 file in input/, found N`**: Pass `--file <filename>` to choose which input file to clean.
- **`Approve refused: the export files hold no data row`**: There is nothing to import. Fix the export (see "If the export fails or warns") and run step 4 again.
- **`Consent/suppression column(s) are not mapped`**: Make a small map file, for example `{"unsubscribed": "Unsubscribed"}` (use `null` instead of the name only to leave it out on purpose), and run the job again with `--map map.json`. Make sure your CRM import actually honours that column.
- **Check the client's columns for consent by hand, on every job.** RowMend knows unsubscribe and consent words in English, French, Spanish, German, Portuguese, Italian, Dutch and Bangla, but no word list is complete (abbreviations, typos and other languages are missed). Open the file, read every column name and the values in any yes/no column, and ask the client if unsure. For a missed column, set `"merge_wins": "yes"` (yes means do not contact) or `"no"` (no means no consent) in the settings, and put it in your map: the export does **not** stop for a column it does not recognise. For names such as `no consent` or `consent withdrawn` RowMend picks no winner and sends differing rows to review; set `merge_wins` once you know what the values mean.
- **`check_run: FAILED`**: Stop immediately and deliver nothing. Inspect the run folder using `python -m cleaner.check_run <input_file> <run_folder> --client <name>` to see the mismatch before fixing settings or reporting a bug.
- **`Approve refused: merge_review.csv has an empty or 'wrong' decision`**: Open `merge_review.csv`, finish checking every group, save, and rerun `--approve`.
- **`This file is too large (over 500 MB)`**: Ask the client to split the file into smaller parts.
- **`This Excel file is password protected`**: Ask the client to remove the password in Excel and resend; never attempt to crack a password.
- **`This Excel file is not a valid zip archive` / `compresses too much`**: Ask the client to re-export as a clean `.xlsx` or `.csv`.
- **`This text file contains NUL bytes and is not UTF-16`**: The file is corrupted or binary (not CSV); ask the client for a fresh UTF-8 CSV or `.xlsx` export.
- **`A run file was changed or removed after the job`**: Do not edit or re-save files in the run folder (only `merge_review.csv`). Run step 4 again.
- **`The last run did not finish successfully`**: Fix what step 4 reported, run it again, then approve.
- **`No settings for client`**: Check the `--client` name against the files in `clients\`.
- **`merge_review.csv lost its columns`** or **`Cannot read merge_review.csv`**: Save it from Excel as **CSV UTF-8** with commas. If columns are gone, run step 4 again.
- **`merge rows are missing`**: Rows were deleted from `merge_review.csv`. Run step 4 again and mark a bad merge `wrong`.
- **`The input file was not added with 'jobs add'`**: Do not copy files into `input\` by hand. Use `jobs add`.
- **`deliver/ could not be filled`**: Send nothing. Close Excel and any program using the job files, then run `--approve` again.
- **`Not everything could be deleted`**: Close Excel or any other program holding a file open, then run `delete` again.

## Final checklist

- [ ] Windows disk encryption is on.
- [ ] Job folder is outside cloud-sync folders and git repos.
- [ ] `verify_inputs: OK` and `check_run: OK` both passed.
- [ ] Every row in `merge_review.csv` is reviewed and has a valid decision (no blanks, no `wrong`).
- [ ] `*_review.csv` and `client_report.html` checked; counts add up.
- [ ] Only approved files from `deliver\` were sent (no `job.json`, no `input\`).
- [ ] Job folder deleted with `python -m cleaner.jobs delete` after the agreed retention period.
