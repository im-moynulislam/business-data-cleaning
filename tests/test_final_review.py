"""Final review before client work: unsubscribed people stay unmailable, different people stay apart."""

import pytest

from cleaner import crm_job
from cleaner.consent_terms import column_kind
from cleaner.errors import CleanerError
from cleaner.export_map import suggest_map
from cleaner.exports import export_run
from cleaner.jobs import add_files, new_job
from cleaner.pipeline import clean_file


def _job(tmp_path, text, settings):
    source = tmp_path / "in.csv"
    source.write_text(text, encoding="utf-8")
    return clean_file(source, settings, "t", output_folder=tmp_path / "out")


PLAIN = {"columns": {"email": {"type": "email"}}}


@pytest.mark.parametrize("column, value", [
    ("Email Status", "Unsubscribed"), ("Status", "Bounced"), ("Status", "cleaned-unsubscribed opt-out"),
    ("Contact Status", "Do Not Contact"), ("Accepts Marketing", "no"), ("Newsletter", "no"),
    ("Subscription Status", "no"), ("Suppressed", "yes"), ("Email Permission", "no"),
])
def test_export_never_drops_a_permission_column_silently(tmp_path, column, value):
    if value.startswith("cleaned-"):
        value = "Opt-out"
    run = _job(tmp_path, f"first_name,last_name,email,{column}\nAnn,Lee,ann@x.com,{value}\n", PLAIN)
    with pytest.raises(CleanerError, match="not mapped"):
        export_run(run["folder"], "hubspot")
    mapping, _ = suggest_map([column], "hubspot", values={column: [value]})
    assert mapping[column] == ""  # export_map must ask, not answer "leave it out" for the owner
    assert export_run(run["folder"], "hubspot", {column: None})["exported"] == 1  # a decision of the owner


@pytest.mark.parametrize("column, value", [("Status", "Active"), ("Priority", "baja"), ("Marketing Campaign", "Spring")])
def test_export_still_leaves_out_ordinary_columns(tmp_path, column, value):
    run = _job(tmp_path, f"first_name,last_name,email,{column}\nAnn,Lee,ann@x.com,{value}\n", PLAIN)
    assert export_run(run["folder"], "hubspot")["dropped_columns"] == [column]


@pytest.mark.parametrize("name", [
    "consent not given", "Consent not received", "consent not obtained", "consent not yet", "opt in not confirmed",
    "subscribed: no longer", "consent missing", "consent not given (yes/no)", "opt-in pending", "consent unknown"])
def test_negation_after_the_consent_word_is_never_read_as_consent(name):
    assert column_kind(name) == "unsure"


def test_consent_not_received_never_exports_as_may_mail(tmp_path):
    run = _job(tmp_path, "last_name,company,email,consent not received\nLee,Acme,ann@x.com,yes\n", PLAIN)
    with pytest.raises(CleanerError, match="direction"):
        export_run(run["folder"], "salesforce", {"company": "Account Name", "consent not received": "Email Opt Out"})


BY_EMAIL = {"columns": {"email": {"type": "email"}, "name": {}},
            "duplicate_groups": [{"columns": ["email"], "action": "merge"}]}


@pytest.mark.parametrize("one, two", [
    ("J Smith", "M Smith"), ("王 伟", "李 伟"), ("John A Smith", "John B Smith"), ("রহিম ক", "রহিম খ")])
def test_initials_and_one_letter_names_are_differences(tmp_path, one, two):
    run = _job(tmp_path, f"name,email\n{one},fam@x.com\n{two},fam@x.com\n", BY_EMAIL)
    assert len(run["cleaned"]) == 0 and len(run["review"]) == 1  # a person looks at the two names


def test_a_missing_middle_initial_is_still_the_same_person(tmp_path):
    run = _job(tmp_path, "name,email\nJohn A. Smith,j@x.com\nJohn Smith,j@x.com\n", BY_EMAIL)
    assert len(run["cleaned"]) == 1 and len(run["review"]) == 0


SIMILAR = {"columns": {"email": {"type": "email"}, "name": {}},
           "duplicate_groups": [{"columns": ["name"], "similar": 0.85, "same_any": ["email"], "action": "merge"}]}


@pytest.mark.parametrize("one, two", [("John Smith", "Joan Smith"), ("Md Arif Hossain", "Md Asif Hossain")])
def test_two_given_names_at_one_family_address_are_not_merged(tmp_path, one, two):
    run = _job(tmp_path, f"name,email\n{one},home@x.com\n{two},home@x.com\n", SIMILAR)
    assert len(run["errors"]) == 0 and len(run["review"]) == 2 and len(run["cleaned"]) == 0


@pytest.mark.parametrize("one, two", [("Diane Steckle", "Diane Steckel"), ("Jack Arroyo", "Arroyo Jack"),
                                      ("Haley C. King", "Haley King")])
def test_surname_typo_order_and_initial_still_merge_on_one_email(tmp_path, one, two):
    run = _job(tmp_path, f"name,email\n{one},d@x.com\n{two},d@x.com\n", SIMILAR)
    assert len(run["errors"]) == 1


def _consent_job(tmp_path, column, rows):
    settings = {"columns": {"email": {"type": "email"}, "phone": {}, "name": {}, column: {}},
                "duplicate_groups": [{"columns": ["name", "phone"], "action": "merge"}]}
    text = f"name,email,phone,{column}\n" + "".join(f"Ann Lee,{email},5551234567,{v}\n" for email, v in rows)
    return _job(tmp_path, text, settings)


@pytest.mark.parametrize("column, value", [("subscribed", "yes"), ("do_not_contact", "no")])
def test_permission_is_not_carried_to_another_address(tmp_path, column, value):
    settings = {"columns": {"email": {"type": "email"}, "phone": {}, "name": {}, column: {}},
                "duplicate_groups": [{"columns": ["name", "phone"], "action": "merge", "survivor": "first"}]}
    run = _job(tmp_path, f"name,email,phone,{column}\nAnn Lee,ann@work.com,5551234567,\n"
                         f"Ann Lee,ann@home.com,5551234567,{value}\n", settings)
    # Changed: the rows are no longer merged at all, so each keeps its own value.
    assert len(run["cleaned"]) == 0 and len(run["errors"]) == 0 and run["review"][column].tolist() == ["", value]


def test_permission_still_fills_in_for_the_same_address(tmp_path):
    settings = {"columns": {"email": {"type": "email"}, "phone": {}, "name": {}, "subscribed": {}},
                "duplicate_groups": [{"columns": ["name", "phone"], "action": "merge", "survivor": "first"}]}
    run = _job(tmp_path, "name,email,phone,subscribed\nAnn Lee,ann@x.com,5551234567,\n"
                         "Ann Lee,ANN@x.com,5551234567,yes\n", settings)
    assert run["cleaned"]["subscribed"].tolist() == ["yes"]


@pytest.mark.parametrize("groups", [[], [{"columns": ["email"], "action": "flag"}],
                                    [{"columns": ["name", "email"], "action": "merge"}]])
def test_an_unsubscribed_address_is_not_mailable_through_another_row(tmp_path, groups):
    settings = {"columns": {"email": {"type": "email"}, "name": {}, "unsubscribed": {}}, "duplicate_groups": groups}
    run = _job(tmp_path, "name,email,unsubscribed\nAnn Lee,ann@x.com,no\nA. Kay,ANN@x.com,yes\n"
                         "Bo Ray,bo@x.com,no\n", settings)
    assert run["cleaned"].loc[run["cleaned"]["unsubscribed"] != "yes", "name"].tolist() == ["Bo Ray"]
    assert 2 in run["review"].index


@pytest.mark.parametrize("spec", [{"aliases": ["Unsubscribed"]}, {"merge_wins": "yes"}])
def test_crm_job_keeps_a_block_column_that_only_the_settings_know(tmp_path, monkeypatch, capsys, spec):
    job = new_job("Test Co", root=tmp_path / "jobs")
    source = tmp_path / "leads.csv"
    header = spec.get("aliases", ["flag"])[0]
    source.write_text(f"first_name,last_name,email,{header}\nAnn,Lee,ann@x.com,yes\n", encoding="utf-8")
    add_files(job, [source])
    settings = {"columns": {"email": {"type": "email"}, "flag": spec}}
    monkeypatch.setattr(crm_job, "load_client", lambda name: settings)
    assert crm_job.main([str(job), "--client", "t", "--target", "hubspot"]) == 1
    assert "flag" in capsys.readouterr().err


@pytest.mark.parametrize("column", ["No Email", "No Mail", "Can Email", "Allow Email", "OK to email", "Email OK",
                                    "Email Opt", "Opt Status", "DNE", "Spam Complaint", "Werbung", "Infolettre"])
def test_export_asks_about_short_permission_names_with_yes_no_values(tmp_path, column):
    run = _job(tmp_path, f"first_name,last_name,email,{column}\nAnn,Lee,ann@x.com,yes\n", PLAIN)
    with pytest.raises(CleanerError, match="not mapped"):
        export_run(run["folder"], "hubspot")


@pytest.mark.parametrize("column", ["VIP", "Has Email", "Kidney Donor", "Active"])
def test_export_does_not_ask_about_other_yes_no_columns(tmp_path, column):
    run = _job(tmp_path, f"first_name,last_name,email,{column}\nAnn,Lee,ann@x.com,yes\n", PLAIN)
    assert export_run(run["folder"], "hubspot")["dropped_columns"] == [column]


def test_an_unclear_row_before_the_refusal_is_reviewed_too(tmp_path):
    settings = {"columns": {"email": {"type": "email"}, "unsubscribed": {}}}
    run = _job(tmp_path, "email,unsubscribed\nann@x.com,maybe\nann@x.com,yes\n", settings)
    assert run["review"].index.tolist() == [2]
