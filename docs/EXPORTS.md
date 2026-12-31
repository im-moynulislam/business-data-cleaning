# CRM Exports (`cleaner.exports`)

Create import-ready CSV files (plain UTF-8 without BOM) from a completed RowMend run folder's `*_cleaned.csv` file only. Rows from `*_review.csv` and `*_errors.csv` are never included.

```bash
python -m cleaner.exports <run_folder> --target hubspot|salesforce [--records contacts|companies] [--map my_map.json] [--country "Canada"]
```

Output files written inside `<run_folder>`:
- `export_<target>.csv`: rows ready to import.
- `export_<target>_skipped.csv`: rows missing required fields, with a `skip_reason` column.

## When an export fails or skips rows
- If there are cleaned rows but none can be exported, the command prints `export: FAILED` and ends with an error. A CRM job then writes no approval, and `--approve` also refuses export files with no data row.
- Skipped rows are counted by reason. Above 20% skipped you get a `WARNING`; find out why before delivering.

## Lists of organisations (`--records companies`)
The default is `--records contacts`. Use `companies` for lists of businesses with no person names. A row then needs a company name or a website. Person and email columns are left out, unless you map them in `--map`.

**These company header names are NOT verified against the live HubSpot or Salesforce products.** Check them in your CRM's import screen.

| RowMend column | HubSpot Companies | Salesforce Accounts |
|---|---|---|
| `company` | `Company name` | `Account Name` |
| `website` | `Website URL` | `Website` |
| `phone` | `Phone number` | `Phone` |
| `address` | `Street address` | `Billing Street` |
| `city` | `City` | `Billing City` |
| `state` | `State/Region` | `Billing State/Province` |
| `postal_code` | `Postal code` | `Billing Zip/Postal Code` |
| `country` | `Country/Region` | `Billing Country` |

## Salesforce only
Use `--target salesforce` for Salesforce. In a HubSpot file the Salesforce wizard shows columns as Unmapped. Import `contacts` as Contacts and `companies` as Accounts. HubSpot files are not changed by any rule below.

### Opt-out checkboxes (`Email Opt Out`, `Do Not Call`)
A column mapped to one of these two headers is written as `TRUE` (do not contact) or `FALSE`. The words are those in `consent_terms.py`. The **column name** gives the direction, and the screen says which was used:

| Column | Value | Written |
|---|---|---|
| block column (`unsubscribed`, `désabonné`, `do_not_call`) | yes / no | `TRUE` / `FALSE` |
| consent column (`subscribed`, `opt_in`) | yes / no | `FALSE` / `TRUE` |

- An unclear value is never written as `FALSE`: the row goes to the skipped file.
- An empty value stays empty, and the rows are counted. **Salesforce may treat an empty checkbox as unchecked (not opted out).** Ask the client about these rows before importing.
- If the name does not show the direction (unknown, or such as `no consent`), the export stops. In the client settings, put the file's header under `"aliases"` of a column named `do_not_contact` or `subscribed`, then clean again.
- A CRM job also stops when `merge_wins` in the settings says the opposite of the column name. The `exports` command does not read settings, so it goes by the name only.

### State and country
Salesforce can refuse a state on a row with no country. Such a state is left empty in the export (the cleaned file keeps it) and counted. `--country "Canada"` (also in `crm_job`) writes **your** country into every exported row whose country is empty, and adds the country column if there is none. Use it only when you know that all those rows are in that country. RowMend never guesses a country.

## Map helper (`cleaner.export_map`)
```bash
python -m cleaner.export_map <run_folder> --target hubspot|salesforce [--records contacts|companies] --out my_map.json
```
It writes one entry for every data column: a CRM header where the whole column name is in a short fixed list, otherwise `null` (left out). If two columns match one header, neither gets it.

The values are checked too (they are never printed):
- A column that is mostly email addresses is never suggested as a website or phone. If its name says so, it is suggested as the email header (contacts, when no other column has it), otherwise `null`. The screen says which.
- A website header needs mostly web addresses. A column with `website` anywhere in its name (such as `service's_website_(if_available)`) is suggested when its values are web addresses.
- With `--records companies` only, a column called `name` or `nom` is suggested as the company name, if no clearer company column exists.

Consent/suppression columns get `""`: replace it with a header or `null`, or the export refuses. It never overwrites a file and never applies it. Open the file, check it, then pass it with `--map`.

## Verification status (checked 2026-12-29)

### HubSpot Contacts
- **Official references checked:**
  - https://knowledge.hubspot.com/import-and-export/set-up-your-import-file
  - https://knowledge.hubspot.com/properties/hubspots-default-contact-properties
- **Verified from official docs:** HubSpot imports CSV files with a header row matching contact properties; `Email` is the primary unique identifier for contacts, with `First name`, `Last name`, and `Phone number` as default contact properties (formatting international phones as `+[country code][number]`).
- **Default header mapping in `exports.py`:**

| RowMend column | Export header | Status |
|---|---|---|
| `first_name` | `First Name` | verified property (`First name`; capitalization unconfirmed) |
| `last_name` | `Last Name` | verified property (`Last name`; capitalization unconfirmed) |
| `email` | `Email` | verified |
| `phone` | `Phone Number` | verified property (`Phone number`; capitalization unconfirmed) |
| `company` | `Company Name` | unconfirmed |
| `job_title` | `Job Title` | unconfirmed |
| `website` | `Website URL` | unconfirmed |
| `address` | `Street Address` | unconfirmed |
| `city` | `City` | unconfirmed |
| `state` | `State/Region` | unconfirmed |
| `postal_code` | `Postal Code` | unconfirmed |
| `country` | `Country/Region` | unconfirmed |

### Salesforce Contacts and Accounts

**Confirmed by a successful live import: none.** The one live test (Developer Edition, Data Import Wizard, 10 company rows) failed on every row, because there was a state (`QC`) and no country. It does not confirm any header.

**Not tested live:** every Contact header below, every Account header above, `Email Opt Out`, `Do Not Call`, the `TRUE`/`FALSE` values, the state rule and `--country`. The Contact names were not checked against Salesforce's documentation either.

| RowMend column | Contact header | Live import |
|---|---|---|
| `first_name` | `First Name` | not confirmed |
| `last_name` | `Last Name` (required) | not confirmed |
| `email` | `Email` | not confirmed |
| `phone` | `Phone` | not confirmed |
| `company` | `Account Name` (required) | not confirmed |
| `job_title` | `Title` | not confirmed |
| `website` | `Website` | not confirmed |
| `address` | `Mailing Street` | not confirmed |
| `city` | `Mailing City` | not confirmed |
| `state` | `Mailing State/Province` | not confirmed |
| `postal_code` | `Mailing Zip/Postal Code` | not confirmed |
| `country` | `Mailing Country` | not confirmed |
| `lead_source` | `Lead Source` | not confirmed |
| `lead_status` | `Lead Status` | not confirmed |

`Lead Status` is a Lead field; on a Contact import it may show as Unmapped. A map made before this change may still say `Company`, `Street` or `State/Province`: the screen warns you, so change them to the names above.

## Custom mapping (`--map`)
Pass a JSON object to add, rename, or explicitly drop columns:

```json
{
  "company": "Organization",
  "unsubscribed": "Do Not Email",
  "internal_note": null
}
```

Any column whose name looks like unsubscribe, opt-out, do-not-contact, bounce, or consent stops the export unless explicitly mapped (or mapped to `null`).
