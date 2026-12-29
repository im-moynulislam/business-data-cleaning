# The 18 CRM cases: what RowMend does today

Tested with `tests/test_crm_cases.py` on small made-up rows.

- **PASS**: does what the case says, with the settings in the last column.
- **WRONG**: does something harmful or different in at least one tested situation.
- **NOT BUILT**: the feature (or part of it) is missing; nothing harmful was seen.

Totals: 8 WRONG, 6 NOT BUILT, 4 PASS. An `xfail` test is a gap that is still open.

| ID | Status | Evidence | Settings needed |
|---|---|---|---|
| C-03 | WRONG | A merge rule on email folds two people on `info@` into one, even with `role_email: review`. Similar names plus one office phone merge John Smith and Joan Smith with no review. | Safe only with `action: review`. |
| C-15 | WRONG | With `action: merge`, similar names on one phone with different emails are merged, not reviewed. | Safe only with `action: review`. |
| C-01 | WRONG | `j.smith@` and `m.smith@` count as equal (single letters are ignored), so one is dropped without review. Other differing emails go to review. No note column. | Merge rule on name + phone. |
| C-11 | WRONG | `canonical` rewrites Unqualified to Qualified and Not Interested to Interested. `allowed` alone works. | Use `allowed` + `invalid: review`; do **not** add `canonical`. |
| C-06 | WRONG | With `phone: true`, `01711111111 / 01822222222` becomes one 22-digit number. With `intl`, and for emails, several values are only sent to review. Extensions are kept. | Do not use `phone: true` where a cell can hold two numbers. |
| C-04 | WRONG | `SMITH, JOHN` splits into first `Smith,` and last `John`; a single name fills both first and last. Titles are removed and the name column keeps single names. | `case: name`, `strip_titles`, two `split` rules. |
| C-09 | WRONG | An unreadable country ("Untied Kingdom") gets `default_country` without a flag. Without a default, a blank country is flagged. | `phone: intl`, `country_column`, `invalid: flag`, no `default_country`. |
| C-14 | WRONG | A merge rule on phone only or company only is carried out. An email rule leaves such rows apart. | Never write a merge rule on phone or company alone. |
| C-02 | NOT BUILT | Bob/Robert are not recognised as one name. They reach review only when a review rule on a shared phone catches them. | Review rule on phone. |
| C-07 | NOT BUILT | `email_typos: true` corrects and logs `gmial.com`; with it off, nothing is suggested. | `email_typos: true` to correct. |
| C-10 | NOT BUILT | Variants with a legal ending are joined and subsidiaries stay apart, but `Acme` is not joined to `Acme Inc`. | `company`, `company_group`. |
| C-16 | NOT BUILT | The client report does not say that a well-formed address may not exist. | None exists. |
| C-17 | NOT BUILT | A 22 MB HubSpot export stays one file, with no warning. The 1,048,576-row limit was not tested. | None exists. |
| C-18 | NOT BUILT | `deliver/` gets the import file, errors, changes and client report, but no merge map (`merge_review.csv` stays internal). | `crm_job`, then `--approve`. |
| C-05 | PASS | McDonald, O'Neil, van der Berg are right; DeShawn and macKay are left alone. | `case: name`. |
| C-08 | PASS | Role and disposable addresses go to review or are flagged as set. | `role_email`, `disposable_email`. |
| C-12 | PASS | `unsubscribed`, `do_not_contact`, `email_bounced` = yes survive a merge whichever row is kept, and reach the export. | Flag columns named like these (or `merge_wins`); map them for export. |
| C-13 | PASS | A blank or `N/A` never replaces a value, whichever row is kept. | Merge rule. |

## Found while testing (not one of the 18 cases)

A CSV file with one cell longer than 131,072 characters stops `clean_file` with a raw `_csv.Error`
("field larger than field limit") instead of a plain message. No test covers this yet.
