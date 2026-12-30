# Client Note: Data Cleaning Service

> **Draft, not legal advice, have it checked before use.**

## What this service does
- Cleans and standardises messy CRM or lead files (CSV, Excel, JSON, or SQLite) using clear, repeatable rules.
- Tidies names, job titles, company endings, phone numbers, web addresses, dates, countries, states, and postal codes where supported.
- Flags or separates duplicate records and questionable entries so no row is silently dropped.
- Produces:
  - a cleaned file ready for import (plus optional HubSpot or Salesforce import format),
  - a review file showing rows that need a person to check them,
  - a rejected file keeping the original values and the reason each row was held back,
  - a change log of automatic corrections to values in the cleaned and review files (newly derived columns and some number formatting are not listed), and
  - a one-page summary report (`client_report.html`) containing counts and categories only (no record values).

## What this service does not do
- It **never guesses** missing or unclear values.
- It does not verify whether a contact is still at a company, whether an email inbox exists, or whether a person has consented to marketing.
- It does not crack passwords on protected Excel files.
- It does not modify your original file.
- It does not provide legal, compliance, or CRM administration advice.

## What files are needed
- One unencrypted export file (`.csv`, `.xlsx`, `.xlsm`, `.json`, `.jsonl`, or SQLite `.db`/`.sqlite`). Password-protected Excel files must have the password removed before sending.
- Confirmation of which columns matter most and which CRM format you need (for example, HubSpot or Salesforce).
- If you want standard spelling or reference rules applied, send the approved list before the job starts.

## Looking at CSV files in Excel
Double-clicking a CSV file lets Excel change values: long phone numbers can turn into `4.42E+11` and leading zeros can disappear. To look safely:

1. Open a blank workbook, click **Data** → **From Text/CSV** and choose the file.
2. Set **File Origin** to **65001: Unicode (UTF-8)** and **Delimiter** to **Comma**, then click **Transform Data**.
3. Under **Applied Steps**, delete **Changed Type**. If the column names are not at the top, click **Use First Row as Headers** and delete **Changed Type** again.
4. Select all columns, click **Transform** → **Data Type** → **Text**, then **Home** → **Close & Load**.

**Never save over** the CSV files you received. If you need a changed copy, use **Save As** with a new name. Import the original CSV file into your CRM, not a copy saved by Excel.

## Privacy, storage, and deletion
- Your data is processed **offline on the service provider's encrypted local computer**—it is not uploaded to online cleaning tools or cloud-sync folders.
- All working files and copies stored in the job folder are **deleted after the agreed number of days** (insert agreed retention period before sending) once delivery is confirmed.
- You should review the **review file** carefully before importing flagged rows into your CRM.

## Your responsibility
- You are responsible for confirming that you have the legal right and any required permissions or notices to share the file for cleaning and to use the cleaned contacts in your CRM.

---

> **Draft, not legal advice, have it checked before use.**
