"""The 18 CRM cases of the plan (verdicts: docs/CRM_CASES.md). xfail = expected by the case, not done yet."""
import pytest
from cleaner import exports, jobs
from cleaner.client_report import build_client_report
from cleaner.crm_job import main as crm_main
from cleaner.settings.load import save_client
from helpers import write_csv

BASE = {"name": {}, "email": {"type": "email", "case": "lower"}, "phone": {}, "company": {}}
FUZZY = {"columns": ["name"], "similar": 0.85, "same_any": ["phone", "email"], "action": "merge"}
STATUSES = ["New", "Qualified", "Interested"]  # the client's list
FLAGS = ["unsubscribed", "do_not_contact", "email_bounced"]
INBOX = [["John Roe", "info@acme.com", "1", "Acme"], ["Mary Poe", "info@acme.com", "2", "Acme"]]
NICK = [["Bob Lee", "bob@a.com", "01711111111", "Old Co"], ["Robert Lee", "robert@b.com", "01711111111", "New Co"]]
SAME_PHONE = [["John Roe", "j@a.com", "01711111111", "Acme"], ["Mary Poe", "m@b.com", "01711111111", "Beta"]]
SAME_COMPANY = [["John Roe", "j@a.com", "1", "Acme"], ["Mary Poe", "m@a.com", "2", "Acme"]]
DOUBT = [["Jon Smith", "jon@a.com", "01711111111", "Acme"], ["John Smith", "john@b.com", "01711111111", "Acme"]]

def gap(reason, strict=True):  # an expected failure: only a failed assert counts
    return pytest.mark.xfail(strict=strict, raises=AssertionError, reason=reason)
def group(*columns, action="merge"):
    return {"columns": list(columns), "action": action}
def people(run, rows, *groups, **columns):
    return run(["name", "email", "phone", "company"], rows, {"columns": {**BASE, **columns}, "duplicate_groups": list(groups)})
def names(run, *values):  # the usual way to get first and last name: two "split" rules
    split = [{"type": "split", "column": c, "from": "name", "part": p} for c, p in (("first", 1), ("last", -1))]
    columns = {"name": {"case": "name", "strip_titles": True}}
    return run(["name"], [[v] for v in values], {"columns": columns, "derive": split})["cleaned"]
def one_column(run, column, values, **spec):
    return run(["id", column], [[str(i), v] for i, v in enumerate(values)], {"columns": {"id": {}, column: spec}})
def status(run, values, **extra):
    return one_column(run, "lead_status", values, allowed=STATUSES, invalid="review", **extra)
def country(run, rows, **extra):
    columns = {"phone": {"phone": "intl", "country_column": "country", "invalid": "flag", **extra}, "country": {}}
    return run(["phone", "country"], rows, {"columns": columns})["cleaned"]
def companies(run, *values):
    return list(one_column(run, "company", values, company=True, company_group=True)["cleaned"]["company"])

@gap("C-01: no note column for extra emails; the pair goes to review")
def test_c01_extra_email_kept_in_a_note(run):
    rows = [["Ann Roe", e, "01711111111", "Acme"] for e in ("ann@acme.com", "aroe@gmail.com")]
    r = people(run, rows, group("name", "phone"))
    assert len(r["cleaned"]) == 1 and "aroe@gmail.com" in r["cleaned"].to_csv()
@gap("C-01: emails differing by one single letter count as equal; the second is dropped without review")
def test_c01_second_email_not_silently_dropped(run):
    rows = [["Smith", e, "01711111111", "Acme"] for e in ("j.smith@acme.com", "m.smith@acme.com")]
    r = people(run, rows, group("name", "phone"))
    assert len(r["review"]) == 1 or "m.smith@acme.com" in r["cleaned"].to_csv()

def test_c02_nickname_sharing_a_phone_goes_to_review(run):
    r = people(run, NICK, group("phone", action="review"))
    assert len(r["review"]) == 2 and len(r["errors"]) == 0
@gap("C-02: nicknames are not recognised, so name matching never pairs Bob with Robert")
def test_c02_nickname_found_by_name_matching(run):
    assert len(people(run, NICK, {**FUZZY, "action": "review"})["review"]) >= 1

def test_c03_review_rule_does_not_merge_a_shared_inbox(run):
    r = people(run, INBOX, group("email", action="review"))
    assert len(r["errors"]) == 0 and len(r["review"]) == 2
@gap("C-03: a shared inbox merges two different people, even with role_email: review")
def test_c03_shared_inbox_never_merges(run):
    r = people(run, INBOX, group("email"), email={"type": "email", "role_email": "review"})
    assert len(r["errors"]) == 0
@gap("C-03: an office phone plus similar names merges two people without review")
def test_c03_office_phone_never_merges(run):
    rows = [[n, f"{n[:4].lower()}@a.com", "01711111111", "Acme"] for n in ("John Smith", "Joan Smith")]
    assert len(people(run, rows, FUZZY)["errors"]) == 0

def test_c04_titles_removed_and_single_name_kept(run):
    assert list(names(run, "Dr. Jane Doe", "SUKARNO")["name"]) == ["Jane Doe", "Sukarno"]
@gap("C-04: 'LAST, First' is not parsed; first and last name come out swapped, with a comma")
def test_c04_last_comma_first(run):
    out = names(run, "SMITH, JOHN")
    assert (out["first"].iloc[0], out["last"].iloc[0]) == ("John", "Smith")
@gap("C-04: a single name is copied into both the first and the last name")
def test_c04_single_name_not_duplicated(run):
    out = names(run, "Sukarno")
    assert sorted([out["first"].iloc[0], out["last"].iloc[0]]) == ["", "Sukarno"]

def test_c05_capitals_and_trusted_mixed_case(run):
    out = names(run, "MCDONALD", "o'neil", "anna van der berg", "DeShawn macKay")
    assert list(out["name"]) == ["McDonald", "O'Neil", "Anna van der Berg", "DeShawn macKay"]

def test_c06_extension_is_kept(run):
    out = one_column(run, "phone", ["+1 415 555 2671 ext 12"], phone="intl")["cleaned"]
    assert out["phone"].iloc[0] == "+14155552671;ext=12"
@gap("C-06: with phone: true, two numbers split by '/' are glued into one long number")
def test_c06_two_phones_never_glued(run):
    assert "0171111111101822222222" not in one_column(run, "phone", ["01711111111 / 01822222222"], phone=True)["cleaned"].to_csv()
@gap("C-06: several values in a cell are not split; the row only goes to review as invalid")
@pytest.mark.parametrize("column, value, spec", [("phone", "+14155552671 / +14155552672", {"phone": "intl"}),
                                                 ("email", "a@x.com, b@x.com", {"type": "email"})])
def test_c06_several_values_become_a_list(run, column, value, spec):
    out = one_column(run, column, [value], invalid="review", **spec)["cleaned"]
    assert list(out[column].str.replace(" ", "")) == [value.replace(" / ", ";").replace(", ", ";")]

def test_c07_typo_domain_changed_when_allowed(run):
    r = one_column(run, "email", ["a@gmial.com"], type="email", email_typos=True)
    assert r["cleaned"]["email"].iloc[0] == "a@gmail.com" and len(r["changes"]) == 1
@gap("C-07: without email_typos nothing suggests the correction")
def test_c07_typo_domain_suggested_in_report(run):
    r = one_column(run, "email", ["a@gmial.com"], type="email")
    assert r["cleaned"]["email"].iloc[0] == "a@gmial.com"
    report = build_client_report(r["folder"]).read_text(encoding="utf-8")
    assert "gmail.com" in report + "".join(r[k].to_csv() for k in ("cleaned", "review", "changes", "summary"))

@pytest.mark.parametrize("action, where", [("review", "review"), ("flag", "cleaned")])
def test_c08_role_and_disposable_follow_settings(run, action, where):
    spec = {"type": "email", "role_email": action, "disposable_email": action}
    r = one_column(run, "email", ["info@acme.com", "b@mailinator.com"], **spec)
    assert len(r[where]) == 2 and all(r[where]["_review_reason" if where == "review" else "_flags"])

def test_c09_row_country_used_else_flagged(run):
    out = country(run, [["01711111111", "Bangladesh"], ["01711111111", ""]])  # second row has no country
    assert list(out["phone"]) == ["+8801711111111", "01711111111"]
    assert list(out["_flags"]) == ["", "Invalid phone"]
@gap("C-09: an unreadable country is silently replaced by default_country")
def test_c09_unknown_country_is_flagged(run):
    assert country(run, [["01711111111", "Untied Kingdom"]], default_country="BD")["_flags"].iloc[0] != ""

def test_c10_variants_joined_subsidiaries_apart(run):
    out = companies(run, *["Acme Inc"] * 2, "ACME Incorporated", "The Acme, Inc.", "Acme Holdings Inc", "Acme UK Ltd")
    assert out == ["Acme Inc"] * 4 + ["Acme Holdings Inc", "Acme UK Ltd"]
@gap("C-10: the name without a legal ending is not joined")
def test_c10_variant_without_ending(run):
    assert companies(run, "Acme Inc", "Acme Inc", "Acme") == ["Acme Inc"] * 3

def test_c11_unknown_value_goes_to_review(run):
    r = status(run, ["New", "Lost"])
    assert list(r["cleaned"]["lead_status"]) == ["New"] and list(r["review"]["lead_status"]) == ["Lost"]
@gap("C-11: canonical rewrites unknown values (Unqualified becomes Qualified)")
def test_c11_canonical_never_changes_meaning(run):
    r = status(run, ["Unqualified", "Not Interested"], canonical=STATUSES)
    assert list(r["review"]["lead_status"]) == ["Unqualified", "Not Interested"]

@pytest.mark.parametrize("survivor", ["first", "last", "most_complete"])
def test_c12_flags_survive_merge_and_export(run, survivor):
    header = ["first_name", "email", "company", *FLAGS]
    rows = [["Ann", "a@x.com", c, *f] for c, f in (("Acme", ("no", "", "no")), ("", ("yes",) * 3), ("", ("", "no", "")))]
    groups = [{**group("email"), "survivor": survivor}]
    r = run(header, rows, {"columns": {c: {} for c in header}, "duplicate_groups": groups})
    kept = r["cleaned"] if len(r["cleaned"]) else r["review"]
    assert [kept[c].iloc[0] for c in FLAGS] == ["yes"] * 3
    if len(r["cleaned"]):
        out = exports.export_run(r["folder"], "hubspot", {c: c for c in FLAGS})["export_path"]
        assert "yes,yes,yes" in out.read_text(encoding="utf-8")
def test_c12_refusal_on_a_rejected_duplicate_sends_first_to_review(run):
    columns = {"email": {"duplicate": "reject"}, "unsubscribed": {}}
    r = run(["email", "unsubscribed"], [["a@x.com", "no"], ["a@x.com", "yes"]], {"columns": columns})
    assert len(r["review"]) == 1 and len(r["cleaned"]) == 0

@pytest.mark.parametrize("survivor", ["first", "last"])
def test_c13_blank_never_overwrites(run, survivor):
    rows = [["Ann", "a@x.com", "01711111111", "N/A"], ["Ann", "a@x.com", "", "Acme"]]
    kept = people(run, rows, {**group("email"), "survivor": survivor})["cleaned"].iloc[0]
    assert (kept["phone"], kept["company"]) == ("01711111111", "Acme")

@pytest.mark.parametrize("rows", [SAME_PHONE, SAME_COMPANY])
def test_c14_email_merge_rule_leaves_them_apart(run, rows):
    assert len(people(run, rows, group("email"))["cleaned"]) == 2
@gap("C-14: a merge rule on phone only or company only is obeyed, with no guard")
@pytest.mark.parametrize("rows, column", [(SAME_PHONE, "phone"), (SAME_COMPANY, "company")])
def test_c14_weak_match_never_merges(run, rows, column):
    assert len(people(run, rows, group(column))["errors"]) == 0

def test_c15_review_rule_sends_doubtful_pair_to_review(run):
    assert len(people(run, DOUBT, {**FUZZY, "action": "review"})["review"]) == 2
@gap("C-15: with action merge, a similar-name pair with different emails is merged without review")
def test_c15_doubtful_pair_in_a_merge_rule_goes_to_review(run):
    assert len(people(run, DOUBT, FUZZY)["review"]) >= 1

@gap("C-16: no report says that a well-formed address may not exist")
def test_c16_report_says_format_is_not_proof(run):
    r = one_column(run, "email", ["a@x.com"], type="email")
    page = build_client_report(r["folder"]).read_text(encoding="utf-8").lower()
    assert "mailbox" in page and "exist" in page

@gap("C-17: the HubSpot export is not split at 20 MB and gives no warning", strict=False)
def test_c17_big_hubspot_file_is_split(run, capsys):
    rows = [[f"a{i}@x.com", "x" * 100_000] for i in range(220)]  # about 22 MB
    r = run(["email", "address"], rows, {"columns": {"email": {}, "address": {}}, "excel_report": False})
    assert exports.main([str(r["folder"]), "--target", "hubspot"]) == 0
    parts = [p for p in r["folder"].glob("export_hubspot*.csv") if "skipped" not in p.name]
    assert len(parts) > 1 and all(p.stat().st_size <= 20 * 1024 * 1024 for p in parts)
    assert "split" in capsys.readouterr().out.lower()

@gap("C-18: deliver/ has no merge map (merge_review.csv is kept internal)", strict=False)
def test_c18_delivery_files(tmp_path):
    settings = {"columns": {"first_name": {}, "email": {}}, "duplicate_groups": [group("email")]}
    save_client("demo", settings)
    job = jobs.new_job("demo", tmp_path / "jobs")
    jobs.add_files(job, [write_csv(tmp_path / "leads.csv", ["first_name", "email"], [["Ann", "a@x.com"]] * 2)])
    assert crm_main([str(job), "--client", "demo", "--target", "hubspot"]) == 0
    review = next(job.glob("output/*/*/merge_review.csv"))
    lines = review.read_text(encoding="utf-8-sig").splitlines()  # the owner types "correct" on every row
    review.write_text("\n".join(t + "correct" if t.startswith("1,") else t for t in lines), encoding="utf-8-sig")
    assert crm_main([str(job), "--approve"]) == 0
    for part in ("export_hubspot.csv", "_errors.csv", "_changes.csv", "client_report.html", "merge"):
        assert list((job / "deliver").glob(f"*{part}*")), part
