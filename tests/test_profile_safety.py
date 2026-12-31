"""TASK 25: suggested settings must be safe. All rows here are made up."""

import json

import pandas as pd
import pytest

from cleaner.profile import profile_table, suggest_settings, write_profile
from cleaner.settings.validate import check_settings

ROWS = 60


def _frame(columns):
    """A table as the reader gives it: text cells, the first data row is row 2."""
    data = {name: [values[i % len(values)] for i in range(ROWS)] for name, values in columns.items()}
    return pd.DataFrame(data, index=range(2, ROWS + 2)).astype(object)


def _suggest(**columns):
    settings = suggest_settings(profile_table(_frame(columns)))
    check_settings(settings)
    return settings["columns"]


def _report(tmp_path, columns):
    folder = write_profile(_frame(columns), "made up.csv", tmp_path)
    text = (folder / "profile.md").read_text(encoding="utf-8")
    assert "## Please confirm" in text
    return text.split("## Please confirm")[1].split("## ")[0]


@pytest.mark.parametrize("header", ["business_unique_id", "business_category", "BusinessType", "company_status",
                                    "business_count", "business_address", "Company Code"])
def test_company_only_for_company_name_columns(header):
    assert "company" not in _suggest(**{header: ["ALPHA ONE", "BETA TWO"]})[header.lower().replace(" ", "_")]


@pytest.mark.parametrize("header", ["company", "business_name", "organisation_name", "account_name",
                                    "BusinessName", "dba_name", "employer"])
def test_company_name_columns_still_get_company(header):
    got = _suggest(**{header: ["ALPHA ONE LTD", "BETA TWO LTD"]})[header.lower()]
    assert got["company"] is True


def test_company_not_for_numbers():
    assert "company" not in _suggest(company=["101", "102", "ALPHA"] )["company"]


@pytest.mark.parametrize("header, values", [
    ("longitude", ["-73.98", "-73.95"]), ("latitude", ["-33.8", "-33.9"]), ("account_balance", ["10", "-5"]),
    ("price_change", ["1", "2", "3", "4", "-1"]), ("difference", ["3", "-3"]), ("quantity", ["5", "-5", "6", "7"])])
def test_no_negative_rule(header, values):
    assert "negative" not in _suggest(**{header: values})[header]


def test_one_rare_negative_is_still_flagged_for_review():
    assert _suggest(quantity=["5"] * 29 + ["-5"])["quantity"]["negative"] == "review"


@pytest.mark.parametrize("header", ["apt/suite", "apt", "unit", "floor", "building", "house", "street", "zip",
                                    "postal", "licence", "License No", "account", "customer_id"])
def test_address_and_id_columns_are_never_numbers(header):
    got = _suggest(**{header: ["12", "14", "2B", "16"] if header != "zip" else ["10001", "10002"]})
    spec = got[header.lower().replace(" ", "_")]
    assert spec.get("type") not in ("number", "whole_number") and "units" not in spec and "id_format" not in spec


@pytest.mark.parametrize("header", ["apt", "apt/suite", "unit", "building"])
def test_flat_numbers_are_not_padded_as_ids(header):
    got = _suggest(**{header: [f"B{n}" for n in range(10, 70)]})
    assert "id_format" not in got[header]


def test_number_needs_95_percent_plain_numbers(tmp_path):
    columns = {"amount": ["10", "20", "30", "40", "2B"]}  # 80% plain
    assert "type" not in _suggest(**columns)["amount"]
    assert "amount" in _report(tmp_path, columns)


def test_units_are_never_letters_stuck_to_numbers():
    stuck = _suggest(weight=["10"] * 59 + ["5kg"])["weight"]
    assert stuck["type"] == "whole_number" and "units" not in stuck
    assert _suggest(weight=["10"] * 59 + ["5 kg"])["weight"]["units"] == ["kg"]


@pytest.mark.parametrize("values", [
    ["01524426032", "01632960123", "01865123456"],  # English, look Bangladeshi
    ["01712345678", "01812345678"], ["212-555-0101", "(415) 555-0102"]])
def test_no_country_is_guessed_from_digits(tmp_path, values):
    spec = _suggest(phone=values)["phone"]
    assert spec["phone"] is True and "default_country" not in spec and "duplicate" not in spec  # TASK 29
    assert "default_country" in _report(tmp_path, {"phone": values})


@pytest.mark.parametrize("country", [["Bangladesh", "BD"], None])
def test_bd_only_with_evidence(country):
    columns = {"phone": ["01712345678"] if country else ["+8801712345678"]}
    if country:
        columns["country"] = country
    assert _suggest(**columns)["phone"]["phone"] == "bd"


def test_other_country_column_gives_international_rule():
    got = _suggest(phone=["212-555-0101"], country=["United States", "US"])["phone"]
    assert (got["phone"], got["country_column"]) == ("intl", "country")


def test_plus_prefixes_give_international_rule():
    assert _suggest(phone=["+14155552671", "+442079460958"])["phone"]["phone"] == "intl"


@pytest.mark.parametrize("header", ["provider_name", "region", "trade_name", "name", "city"])
def test_no_title_case_on_names_and_places(header):
    values = ["NHS Trust", "McKay Care", "Île-de-France", "ABC kids"]
    assert _suggest(**{header: values})[header].get("case") is None
    assert _suggest(**{header: ["ALPHA HOUSE", "BETA HOUSE"]})[header].get("case") is None


def test_person_contact_name_needs_95_percent_one_case():
    assert _suggest(contact_name=["JANE DOE", "RICK ROE"])["contact_name"]["case"] == "name"
    assert "case" not in _suggest(contact_name=["JANE DOE", "Rick Roe"])["contact_name"]


def test_canonical_only_for_capital_or_spacing_variants():
    assert _suggest(status=["Open", "open", "Closed"])["status"]["canonical"] == "auto"
    for header, values in [("status", ["Open", "Closed"]),
                           ("tags", ["a|b", "A|B", "c"]), ("tags", ["a; b", "A; B", "c"]),
                           ("size", ["1", "2", "3"]), ("group_code", ["ab", "AB", "cd"]),
                           ("kind", ["Partner", "partner", "Partnr", "Partner"] + ["Partner"] * 8),
                           ("note", ["Called and left a long message for the manager about renewal",
                                     "called and left a long message for the manager about renewal"])]:
        assert "canonical" not in _suggest(**{header: values})[header], (header, values)


def test_canonical_that_would_also_change_spelling_is_asked(tmp_path):
    columns = {"kind": ["A.B.", "AB", "ab", "ab"]}  # auto would also change the dots
    assert "canonical" not in _suggest(**columns)["kind"]
    assert "canonical" in _report(tmp_path, columns)


def test_email_typos_is_asked_not_suggested(tmp_path):
    columns = {"email": [f"p{i}@x.example" for i in range(ROWS)]}
    assert "email_typos" not in _suggest(**columns)["email"]
    assert "email_typos" in _report(tmp_path, columns)


def test_duplicate_rules_are_review_only_and_never_one_weak_column():
    frame = _frame({"first_name": ["Jo"], "last_name": ["Lee"], "company": ["ALPHA"],
                    "phone": [f"+8801712{i:06d}" for i in range(ROWS)]})
    settings = suggest_settings(profile_table(frame))
    assert all("duplicate" not in settings["columns"][c] for c in ("first_name", "last_name", "company", "phone"))
    for group in settings["duplicate_groups"]:
        assert group["action"] == "review" and group["same_any"]


def test_report_questions_hold_no_values(tmp_path):
    asked = _report(tmp_path, {"phone": ["01524426032"], "email": ["secret@x.example"]})
    assert "01524426032" not in asked and "secret" not in asked
    json.dumps(asked)
