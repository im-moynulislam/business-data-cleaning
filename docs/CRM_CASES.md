# The 18 CRM cases: what RowMend does today

Tested with `tests/test_crm_cases.py` on small made-up rows.

- **PASS**: does what the case says, with the settings in the last column.
- **WRONG**: does something harmful or different in at least one tested situation.
- **NOT BUILT**: the feature (or part of it) is missing; nothing harmful was seen.

Totals: 0 WRONG, 0 NOT BUILT, 18 PASS. An `xfail` test is a gap that is still open.

| ID | Status | Evidence | Settings needed |
|---|---|---|---|
| C-03 | PASS | Shared mailbox addresses (`info@`, `sales@` ...) never merge records; similar names sharing an office phone go to review instead of merging. | Merge or review rule. |
| C-15 | PASS | With `action: merge`, similar-but-not-identical names without an identical name (ignoring case, punctuation, titles; single-letter initials kept) or shared non-shared email go to review. | Merge or review rule. |
| C-01 | PASS | Emails are compared exactly (case and outer spaces ignored). Rows with different non-empty emails never merge automatically, also not through a chain of matches: they all go to review. A row with `do_not_call` (or the same meaning) sends every other row with the same phone number to review. | Merge rule. |
| C-11 | PASS | `canonical` allows capitals, spacing, punctuation and clear one-letter typos of longer words only; values adding/removing `un`, `not`, `non`, `in`, `dis` stay unchanged so `allowed` sends them to review. | `canonical` + `allowed` + `invalid: review`. |
| C-06 | PASS | Multiple phones or emails separated by `/ , ; \|` or `or` are never glued together: each is cleaned alone and joined with `;` (invalid parts keep the original and flag/review it). Extensions and single numbers with `/` stay one number. Export skips `;` lists. | `phone: true/bd/intl` or `type: email`. |
| C-04 | PASS | `SMITH, JOHN` splits into first `John` and last `Smith` without commas; suffixes after a comma (`Smith, Jr.`, `John Smith, PhD`) are not treated as first names; single names go to `first` with `last` empty while the full name stays whole. | `case: name`, `strip_titles`, two `split` rules. |
| C-09 | PASS | A filled but unrecognised country is never replaced by `default_country`; the phone is left unchanged and flagged. `default_country` is used only when the country is empty. | `phone: intl`, `country_column`, `invalid: flag`. |
| C-14 | PASS | A merge rule whose match columns are only phone and/or company never merges automatically; matching rows go to review with a reason. | Merge or review rule. |
| C-02 | PASS | Common English nicknames (`Bob`/`Robert`, `Bill`/`William`, ...) with the same last name and a shared phone or email go to review even in a merge rule, never merge automatically, and names stay unchanged. | Similar-name merge or review rule with `same`/`same_any`. |
| C-07 | PASS | `email_typos: true` corrects and logs `gmial.com`; when off, the value stays unchanged, the row is flagged `possible email typo` (not rejected), and the client report shows only the category count. | `email_typos: true` to correct, or `type: email` to flag. |
| C-10 | PASS | Variants with a legal ending are joined and subsidiaries stay apart; `Acme` stays `Acme`: `company_group` never adds a legal ending or a word, and never removes a comma between names. | `company`, `company_group`. |
| C-16 | PASS | The client report states in plain words that a correctly written email address does not prove that the mailbox exists or can receive mail. | Built into `client_report.html`. |
| C-17 | PASS | The HubSpot export is split into parts within 1,048,576 rows and 20 MB, with a warning that gives the number of parts. | `export --target hubspot` |
| C-18 | PASS | `deliver/` also gets `merge_map.csv` (row numbers only) and every export part; `merge_review.csv` stays internal. | `crm_job`, then `--approve`. |
| C-05 | PASS | McDonald, O'Neil, van der Berg are right; DeShawn and macKay are left alone. | `case: name`. |
| C-08 | PASS | Role and disposable addresses go to review or are flagged as set. | `role_email`, `disposable_email`. |
| C-12 | PASS | `unsubscribed`, `do_not_contact`, `email_bounced` = yes survive a merge whichever row is kept, and reach the export. | Flag columns named like these (or `merge_wins`); map them for export. |
| C-13 | PASS | A blank or `N/A` never replaces a value, whichever row is kept. | Merge rule. |

## Found while testing (not one of the 18 cases)

Fixed: a CSV file with a cell longer than 131,072 characters (or any other `csv.Error`, including during delimiter detection) now raises a plain `CleanerError` with the line number and no cell content, without raising the field limit.
