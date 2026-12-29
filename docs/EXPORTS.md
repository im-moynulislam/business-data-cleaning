# CRM Exports (`cleaner.exports`)

Create import-ready CSV files (plain UTF-8 without BOM) from a completed RowMend run folder's `*_cleaned.csv` file only. Rows from `*_review.csv` and `*_errors.csv` are never included.

```bash
python -m cleaner.exports <run_folder> --target hubspot|salesforce [--map my_map.json]
```

Output files written inside `<run_folder>`:
- `export_<target>.csv`: rows ready to import.
- `export_<target>_skipped.csv`: rows missing required fields, with a `skip_reason` column.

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
