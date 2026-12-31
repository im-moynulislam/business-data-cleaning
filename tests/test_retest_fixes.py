"""TASK 29: what the second practice run found. All rows here are made up."""

import json

import pandas as pd
import pytest

from cleaner import export_map
from cleaner.export_map import suggest_map
from cleaner.profile import profile_table, suggest_settings, write_profile
from cleaner.report_categories import categorise_text
from cleaner.rules.column_rules import apply_column_rules
from cleaner.rules.company import company_name
from cleaner.rules.intl_phone import format_phone
from cleaner.settings.validate import check_settings


def _frame(columns, rows=20):
    data = {name: [values[i % len(values)] for i in range(rows)] for name, values in columns.items()}
    return pd.DataFrame(data, index=range(2, rows + 2)).astype(object)


def _suggest(**columns):
    settings = suggest_settings(profile_table(_frame(columns)))
    check_settings(settings)
    return settings


def _confirm(tmp_path, columns):
    folder = write_profile(_frame(columns), "made up.csv", tmp_path)
    return (folder / "profile.md").read_text(encoding="utf-8").split("## Please confirm")[1].split("## ")[0]


# ---- 1. phone rules

@pytest.mark.parametrize("header, value", [
    ("contact_phone", "9175750001"), ("phone_number", "01524400001"),
    ("telephone1", "(418) 629-0001"), ("telecopieur1", "(418) 629-0002")])
def test_phone_column_always_gets_a_rule(tmp_path, header, value):
    spec = _suggest(**{header: [value]})["columns"][header]
    assert (spec["phone"], spec["invalid"]) == (True, "flag") and "default_country" not in spec
    assert "default_country" in _confirm(tmp_path, {header: [value]})


@pytest.mark.parametrize("name_column", ["name", "business_name", "nom"])
def test_phone_counts_for_the_duplicate_rule(name_column):
    groups = _suggest(**{name_column: ["Alpha Care", "Beta Home"], "phone_number": ["01524400001"]})["duplicate_groups"]
    assert groups == [{"columns": [name_column], "similar": 0.85, "same_any": ["phone_number"], "action": "review"}]


@pytest.mark.parametrize("value", [
    "418 629-0001, poste 201", "418 629-0001 poste 201", "418 629-0001 - 201", "418 629-0001 (201)",
    "418 629-0001 201", "4186290001 201", "01524 400001 201", "418 629-0001 418 629-0002", "629-0001 629-0002",
    "418 629-0001\n418 629-0002", "418 629-0001 - 418 629-0002", "418 629-0001 / 0002", "5145550001.0",
    "+44 (0)1524 400001", "2024-05-01", "12-05-2024", "12-34"])
def test_plain_phone_rule_never_damages(value):
    assert apply_column_rules(value, {"phone": True})[0] == value


@pytest.mark.parametrize("value, expected", [
    ("(418) 629-0001", "4186290001"), ("01524 400001", "01524400001"), ("06.12.34.56.00", "0612345600"),
    ("+1 (418) 629-0001", "+14186290001"),
    ("017-1111 1111", "01711111111"), ("+880-1921-464648", "+8801921464648"), ("030 / 1234567", "0301234567"),
    ("418 629-0001 / 418 629-0002", "4186290001;4186290002")])
def test_plain_phone_rule_still_tidies(value, expected):
    assert apply_column_rules(value, {"phone": True})[0] == expected


@pytest.mark.parametrize("value", ["418 629-0001 - 201", "418 629-0001 418 629-0002", "418 629-0001 / 0002",
                                   "418 629-0001 (201)", "2024-05-01"])
def test_intl_rule_leaves_unclear_values(value):
    assert format_phone(value, "CA") == value


@pytest.mark.parametrize("extra, country", [
    ({"state": ["NY", "NJ", "New York"]}, "US"), ({"province": ["QC", "Québec"]}, "CA"),
    ({"postcode": ["LA1 4XY", "M1 2AB"]}, "GB"), ({"code_postal": ["G1R 4P5", "H2X1Y4"]}, "CA"),
    ({"zip": ["10001", "07030-1234"]}, "US"), ({"state": ["NY"], "zip": ["10001"]}, "US")])
def test_strong_evidence_gives_a_default_country(tmp_path, extra, country):
    columns = {"phone": ["(418) 629-0001"], **extra}
    spec = _suggest(**columns)["columns"]["phone"]
    assert (spec["phone"], spec["default_country"]) == ("intl", country)
    asked = _confirm(tmp_path, columns)
    assert f'"{country}"' in asked and next(iter(extra)) in asked and "629-0001" not in asked


@pytest.mark.parametrize("extra", [
    {"postal_code": ["75001", "69002"]},  # five digits alone: also France, Germany ...
    {"state": ["NSW", "VIC"]}, {"state": ["WA"]}, {"state": ["NY", "ON"]},
    {"state": ["NY"], "postcode": ["LA1 4XY"]}, {"province": ["QC"], "zip": ["10001"]},
    {"state": ["NY"] * 8 + ["Bavaria"] * 2}, {"state": ["NY"], "country": ["Narnia"]},
    {"postcode": ["LA1 4XY", "G1R 4P5"]}])
def test_weak_or_conflicting_evidence_gives_no_country(extra):
    spec = _suggest(phone=["01524400001"], **extra)["columns"]["phone"]
    assert spec["phone"] is True and "default_country" not in spec


# ---- 2 and 3. export map

def test_email_column_is_never_a_website_or_phone():
    values = {"internet": ["a@x.example", "b@y.example"], "telephone": ["c@x.example"]}
    notes = []
    mapping, _ = suggest_map(["internet"], "hubspot", values=values, notes=notes)
    assert mapping == {"internet": "Email"} and "internet" in notes[0] and "@" not in notes[0]
    assert suggest_map(["telephone"], "hubspot", "companies", values=values)[0] == {"telephone": None}
    both = {"email": ["a@x.example"], **values}
    mapping, clashes = suggest_map(["email", "internet"], "hubspot", values=both)
    assert mapping == {"email": "Email", "internet": None} and not clashes


def test_website_needs_web_addresses():
    values = {"website": ["call us", "none"], "service's_website_(if_available)": ["www.x.example", "http://y.example/a"]}
    mapping, _ = suggest_map(["website"], "hubspot", values=values)
    assert mapping == {"website": None}
    column = "service's_website_(if_available)"
    assert suggest_map([column], "hubspot", "companies", values=values)[0] == {column: "Website URL"}


@pytest.mark.parametrize("column", ["name", "nom"])
def test_name_is_the_company_only_for_company_lists(column):
    values = {column: ["Alpha Care"], "trade_name": ["Alpha"]}
    assert suggest_map([column], "salesforce", "companies", values=values)[0] == {column: "Account Name"}
    assert suggest_map([column], "salesforce", "contacts", values=values)[0] == {column: None}
    for clearer in ("company_name", "trade_name"):
        assert suggest_map([column, clearer], "hubspot", "companies", values=values)[0][column] is None


def test_command_reads_values_but_never_prints_them(tmp_path, capsys):
    run = tmp_path / "run é"
    run.mkdir()
    pd.DataFrame({"_source_row": ["2"], "nom": ["Secret Garderie"], "internet": ["secret@x.example"]}).to_csv(
        run / "x_cleaned.csv", index=False, encoding="utf-8-sig")
    out = tmp_path / "map.json"
    assert export_map.main([str(run), "--target", "hubspot", "--records", "companies", "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8")) == {"nom": "Company name", "internet": None}
    printed = capsys.readouterr().out
    assert "internet" in printed and "Secret" not in printed and "secret" not in printed


# ---- 4, 5, 6

@pytest.mark.parametrize("header, values", [
    ("postal_code", [f"LA{i} {i % 9}XY" for i in range(20)]),
    ("postcode", [f"M{i} {i % 9}AB" for i in range(20)]),
    ("code_postal", [f"G{i % 9}R {i % 9}P{i // 9}" for i in range(20)])])
def test_postal_codes_are_never_duplicates(header, values):
    assert "duplicate" not in _suggest(**{header: values})["columns"][header]


@pytest.mark.parametrize("action", ["repeated spaces made one", "trimmed spaces", "Bangla digits written as 0-9",
                                    "removed hidden / look-alike characters", "1.5k written as 1500",
                                    "multiple email addresses cleaned and separated with ;"])
def test_change_texts_have_a_category(action):
    assert categorise_text(action) != "other"


def test_repeated_spaces_are_extra_spaces():
    assert categorise_text("repeated spaces made one") == "Extra spaces removed"


@pytest.mark.parametrize("raw, expected", [
    ("MCMILLEN MACHINERY", "McMillen Machinery"), ("MCDONALD'S LTD", "McDonald's Ltd"),
    ("SMITH-MCKAY & SONS", "Smith-McKay & Sons"), ("(MCKAY) HOMES", "(McKay) Homes"),
    ("MACKENZIE MACHINES", "Mackenzie Machines"), ("McMillen MACHINERY", "McMillen MACHINERY")])
def test_mc_names_in_companies(raw, expected):
    assert company_name(raw) == expected


@pytest.mark.parametrize("header", ["contact_id", "hotel_code", "cell_ref"])
def test_an_identifier_is_never_given_a_phone_rule(header):
    spec = _suggest(**{header: ["4186290001", "4186290002"], "state": ["NY"]})["columns"][header]
    assert "phone" not in spec
