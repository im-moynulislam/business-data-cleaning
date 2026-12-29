# Practice CRM Datasets — Expected Outcomes

Generate all three synthetic input files (fixed seed `20261229`, 300 rows each):

```powershell
python samples/practice/make_practice.py
```

All names, companies, phones, and reserved `example.*` emails are invented.

## A. `a_us_tradeshow.csv` (`settings_a.json`)
- Header on row 3 (2 title lines skipped automatically via `header_row: "auto"`).
- **Row 4 & Row 5 (`US-0001`, `US-0002`)**: duplicate person (`Ada Lovelace`, same email). One row stays (keeping `unsubscribed = "yes"`), and the other goes to `errors` with `Merged into row ...`.
- **Row 6 (`US-0003`)**: invalid email (`not-an-email`) → goes to `review`.
- **Row 7 (blank `lead_id`)**: missing required `lead_id` → goes to `errors`.
- **Row 8 (`US-0005`)**: invalid phone (`123`) → goes to `review`.
- Rule: `300 input rows = cleaned + review + errors`.

## B. `b_eu_export.csv` (`settings_b.json`)
- Semicolon-separated, Windows-1252 (`cp1252`), accented European names, German country names, `dd/mm/yyyy` dates.
- **Row 2 (blank `lead_id`)**: missing required `lead_id` → goes to `errors`.
- **Row 3 (`EU-0002`)**: disposable email (`mailinator.com`) → goes to `review`.
- **Row 4 (`EU-0003`)**: unknown country (`Atlantis`) → goes to `review`.
- Accented names (`René`, `Müller`, `Élodie`, `Søren`) remain readable and dates standardise to `YYYY-MM-DD`.
- Rule: `300 input rows = cleaned + review + errors`.

## C. `c_excel_crm.xlsx` (`settings_c.json`)
- Multi-sheet workbook (`EmptySheet`, `Leads`, `Archive`); `Leads` uses merged header cells across rows 1–2 and ends with a `Total` row (row 303), dropped by `drop_total_rows: true`.
- **Row 3 (`XL-0001`)**: lost leading zero in US `postal_code` (`2134`) → restored to `02134`.
- **Row 4 (`XL-0002`)**: formula-like text (`=SUM(1,2)`) in `notes` → kept safely as text and prefixed with `'` on CRM export.
- **Row 5 (blank `lead_id`)**: missing required `lead_id` → goes to `errors`.
- **Row 6 (`XL-0004`)**: invalid email (`bad@@example.com`) → goes to `review`.
- Rule: `300 input rows = cleaned + review + errors`.

## Found problems
- None. `tests/test_practice_jobs.py` passes (checked on Linux, Python 3.13).
