"""Tests for merge safety guards (C-01, C-03, C-14, C-15)."""

from cleaner.check_run import check_run

BASE = {"name": {}, "email": {"type": "email", "case": "lower"}, "phone": {}, "company": {}}
FUZZY = {"columns": ["name"], "similar": 0.85, "same_any": ["phone", "email"], "action": "merge"}


def _people(run, rows, *groups, **extra_cols):
    return run(["name", "email", "phone", "company"], rows,
               {"columns": {**BASE, **extra_cols}, "duplicate_groups": list(groups)})


def test_c14_phone_or_company_only_never_merges(run):
    phone_rows = [["John Roe", "j@a.com", "01711111111", "Acme"], ["Mary Poe", "m@b.com", "01711111111", "Beta"]]
    r1 = _people(run, phone_rows, {"columns": ["phone"], "action": "merge"})
    assert len(r1["errors"]) == 0 and len(r1["review"]) == 2
    assert all("phone/company" in why for why in r1["review"]["_review_reason"])

    comp_rows = [["John Roe", "j@a.com", "1", "Acme"], ["Mary Poe", "m@a.com", "2", "Acme"]]
    r2 = _people(run, comp_rows, {"columns": ["company"], "action": "merge"})
    assert len(r2["errors"]) == 0 and len(r2["review"]) == 2


def test_c03_shared_mailbox_never_merges_exact_or_fuzzy(run):
    inbox = [["John Roe", "info@acme.com", "1", "Acme"], ["Mary Poe", "info@acme.com", "2", "Acme"]]
    r = _people(run, inbox, {"columns": ["email"], "action": "merge"})
    assert len(r["errors"]) == 0 and len(r["review"]) == 2
    assert all("shared mailbox" in why.lower() for why in r["review"]["_review_reason"])

    r2 = _people(run, inbox, {"columns": ["name"], "similar": 0.8, "same_any": ["email"], "action": "merge"})
    assert len(r2["errors"]) == 0


def test_c15_initials_and_similar_names_not_auto_merged(run):
    initials = [["J. Smith", "j@acme.com", "01711111111", "Acme"], ["M. Smith", "m@acme.com", "01711111111", "Acme"]]
    r = _people(run, initials, FUZZY)
    assert len(r["errors"]) == 0 and len(r["review"]) == 2

    doubt = [["Jon Smith", "jon@a.com", "01711111111", "Acme"], ["John Smith", "john@b.com", "01711111111", "Acme"]]
    r2 = _people(run, doubt, FUZZY)
    assert len(r2["errors"]) == 0 and len(r2["review"]) == 2


def test_c01_other_emails_created_only_when_needed_and_check_run_passes(run, tmp_path):
    same_email = [["Ann Roe", "ann@acme.com", "01711111111", "Acme"], ["Ann Roe", "ANN@acme.com", "01711111111", "Acme"]]
    r_same = _people(run, same_email, {"columns": ["name", "phone"], "action": "merge"})
    assert len(r_same["cleaned"]) == 1 and "other_emails" not in r_same["cleaned"].columns

    diff_email = [["Smith", "j.smith@acme.com", "01711111111", "Acme"], ["Smith", "m.smith@acme.com", "01711111111", "Acme"]]
    r_diff = _people(run, diff_email, {"columns": ["name", "phone"], "action": "merge"})
    # Changed: different emails never merge automatically, both rows go to review.
    assert len(r_diff["cleaned"]) == 0 and len(r_diff["errors"]) == 0 and len(r_diff["review"]) == 2
    assert sorted(r_diff["review"]["email"]) == ["j.smith@acme.com", "m.smith@acme.com"]
    assert "other_emails" not in r_diff["review"].columns

    input_file = tmp_path / "input.csv"
    settings = {"columns": BASE, "duplicate_groups": [{"columns": ["name", "phone"], "action": "merge"}]}
    assert check_run(input_file, settings, r_diff["folder"]) == []


def test_extra_email_survives_a_second_merge_and_nicknames_never_merge(tmp_path):
    header = ["full_name", "email", "phone", "code"]
    cols = {"full_name": {}, "email": {"type": "email"}, "phone": {}, "code": {}}
    groups = [{"columns": ["full_name", "phone"], "action": "merge"},
              {"columns": ["full_name"], "action": "merge", "survivor": "last"}]
    rows = [["Ann Lee", "a@x.com", "111", "1"], ["Ann Lee", "old@x.com", "111", ""], ["Ann Lee", "a@x.com", "222", ""]]
    out = _clean(tmp_path / "one", header, rows, cols, groups)
    # Changed: a second email address stops the merge; every address stays on its own row.
    assert out["errors"].empty and out["cleaned"].empty
    assert sorted(out["review"]["email"]) == ["a@x.com", "a@x.com", "old@x.com"]
    rows = [["Bob Smith", "b@x.com", "1", ""], ["Robert Smith", "b@x.com", "1", ""]]
    keep = [{"columns": ["email"], "action": "merge", "on_conflict": "keep"}]
    out = _clean(tmp_path / "two", header, rows, cols, keep)
    assert out["errors"].empty and len(out["review"]) == 2


def _clean(folder, header, rows, columns, groups):
    """Run clean_file on a small made-up file and read the three row files."""
    import csv
    import pandas
    from cleaner.pipeline import clean_file
    folder.mkdir()
    source = folder / "in.csv"
    with source.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle).writerows([header, *rows])
    run = clean_file(source, {"columns": columns, "duplicate_groups": groups}, "x", folder / "out")["folder"]
    return {k: pandas.read_csv(run / f"x_{k}.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
            for k in ("cleaned", "review", "errors")}
