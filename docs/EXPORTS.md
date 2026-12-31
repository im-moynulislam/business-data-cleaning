# CRM Exports (`cleaner.exports`)

Create import-ready CSV files (plain UTF-8 without BOM) from a completed RowMend run folder's `*_cleaned.csv` file only. Rows from `*_review.csv` and `*_errors.csv` are never included.

```bash
python -m cleaner.exports <run_folder> --target hubspot|salesforce [--records contacts|companies] [--map my_map.json]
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

### Salesforce Leads
- **Official references checked:**
  - https://help.salesforce.com/s/articleView?language=en_US&id=xcloud.essentials_import_checklist.htm&type=5
  - https://help.salesforce.com/s/articleView?language=en_US&id=sales.lead_import_wizard.htm&type=5
  - https://help.salesforce.com/s/articleView?id=000381876&language=en_US&type=1
- **Verified from official docs:** Salesforce CSV imports use UTF-8 encoding with comma delimiters. Required fields for Leads include `Last Name` and `Company`; `First Name` and `Email` are standard mapped fields.
- **Default header mapping in `exports.py`:**

| RowMend column | Export header | Status |
|---|---|---|
| `first_name` | `First Name` | verified |
| `last_name` | `Last Name` | verified (required) |
| `email` | `Email` | verified |
| `phone` | `Phone` | unconfirmed |
| `company` | `Company` | verified (required) |
| `job_title` | `Title` | unconfirmed |
| `website` | `Website` | unconfirmed |
| `address` | `Street` | unconfirmed |
| `city` | `City` | unconfirmed |
| `state` | `State/Province` | unconfirmed |
| `postal_code` | `Zip/Postal Code` | unconfirmed |
| `country` | `Country` | unconfirmed |
| `lead_source` | `Lead Source` | unconfirmed |
| `lead_status` | `Lead Status` | unconfirmed |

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
