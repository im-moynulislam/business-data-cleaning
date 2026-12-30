"""TASK 24: never damage a company or person name. All rows here are made up."""

import csv
from pathlib import Path

import pandas as pd
import pytest

from cleaner.pipeline import clean_file
from cleaner.rules.company import company_name, consolidate
from cleaner.rules.names import name_case


def _run(tmp_path, headers, rows, settings):
    source = tmp_path / "in put é.csv"
    with source.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle).writerows([headers, *rows])
    folder = Path(clean_file(source, settings, "d", output_folder=tmp_path / "out")["folder"])
    tables = {n: pd.read_csv(folder / f"d_{n}.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
              for n in ("cleaned", "review", "errors", "changes")}
    assert len(tables["cleaned"]) + len(tables["review"]) + len(tables["errors"]) == len(rows)
    return tables


@pytest.mark.parametrize("before, after", [
    ("BEGUM, MOSAMMAT S.", "Begum, Mosammat S."),
    ("DOE, JANE; ROE, RICK", "Doe, Jane; Roe, Rick"),
    ("Acme, Inc.", "Acme Inc"),
    ("ACME,INC.", "Acme Inc"),
    ("Doe, Jane Plumbing, LLC", "Doe, Jane Plumbing LLC"),
    ("Acme Inc,", "Acme Inc,"),
    ("BEGUM, A.G.", "Begum, A.G."),
])
def test_only_the_comma_before_a_legal_ending_goes(before, after):
    assert company_name(before) == after


@pytest.mark.parametrize("before, after", [
    ("J.C. MECHANICAL CORP", "J.C. Mechanical Corp"),
    ("A.B.C. SUPPLY", "A.B.C. Supply"),
    ("SMITH, J.C.", "Smith, J.C."),
    ("(J.C.) PAINTING", "(J.C.) Painting"),
    ("AR KLEAN LLC", "AR Klean LLC"),
    ("HOUSE OF XO", "House of XO"),
    ("CASA DE LA LUZ", "Casa de la Luz"),
    ("Ar Klean LLC", "Ar Klean LLC"),
])
def test_initials_and_two_letter_words_keep_capitals(before, after):
    assert company_name(before) == after


def test_person_name_initials_before_a_comma():
    assert name_case("J.C., SMITH") == "J.C., Smith"


@pytest.mark.parametrize("names", [
    ["Acme Inc", "Acme Inc", "Acme"],
    ["Acme Inc", "Acme Inc", "Acme Group Inc"],
    ["Begum Mosammat", "Begum Mosammat", "Begum, Mosammat"],
    ["Acme Co Lee, Ann", "Acme Co Lee, Ann", "Acme Co"],
])
def test_company_group_keeps_words_ending_and_commas(names):
    assert consolidate(dict(enumerate(names))) == {}


def test_company_group_still_joins_the_same_name():
    assert consolidate({1: "Acme Inc", 2: "Acme Inc", 3: "ACME, Incorporated"}) == {3: "Acme Inc"}


def test_repeated_spaces_in_ordinary_text_only(tmp_path):
    settings = {"columns": {"street": {}, "record_id": {}, "phone": {"phone": True}}}
    got = _run(tmp_path, ["street", "record_id", "phone", "extra"],
               [["EAST   31  STREET", "A  1", "call   me", "one  two\nthree   four"]], settings)
    row = got["cleaned"].iloc[0]
    assert (row["street"], row["record_id"], row["phone"]) == ("EAST 31 STREET", "A  1", "call   me")
    assert row["extra"].replace("\r\n", "\n") == "one two\nthree four"
    assert set(got["changes"]["column"]) == {"street", "extra"}


def _merge(columns, spec, **more):
    return {"columns": {c: spec.get(c, {}) for c in columns},
            "duplicate_groups": [{"columns": more.pop("on"), "action": "merge", **more}]}


@pytest.mark.parametrize("second", [["Jo Lee", "Sylhet", ""], ["Jo Lee", "", ""], ["jo lee", "Dhaka", ""]])
def test_name_only_merge_sends_differing_rows_to_review(tmp_path, second):
    columns = ["name", "city", "note"]
    got = _run(tmp_path, columns, [["Jo Lee", "Dhaka", ""], second],
               _merge(columns, {}, on=["name"], on_conflict="keep"))
    assert (len(got["cleaned"]), len(got["review"]), len(got["errors"])) == (0, 2, 0)
    assert got["review"]["_review_reason"].str.contains("only a name").all()


def test_person_and_company_names_together_are_still_only_names(tmp_path):
    columns = ["full_name", "company", "city"]
    got = _run(tmp_path, columns, [["Jo Lee", "Acme", "Dhaka"], ["Jo Lee", "Acme", "Sylhet"]],
               _merge(columns, {}, on=["full_name", "company"]))
    assert len(got["review"]) == 2


def test_identical_rows_still_merge(tmp_path):
    columns = ["name", "city"]
    got = _run(tmp_path, columns, [["Jo Lee", "Dhaka"], ["Jo Lee", "Dhaka"]], _merge(columns, {}, on=["name"]))
    assert len(got["cleaned"]) == 1 and len(got["errors"]) == 1


def test_a_non_name_match_column_merges_as_before(tmp_path):
    columns = ["name", "email", "city"]
    got = _run(tmp_path, columns, [["Jo Lee", "jo@x.example", "Dhaka"], ["Jo Lee", "jo@x.example", ""]],
               _merge(columns, {"email": {"type": "email"}}, on=["name", "email"]))
    assert len(got["cleaned"]) == 1 and len(got["errors"]) == 1


@pytest.mark.parametrize("before, after", [
    ("BEGUM, S. A.", "Begum, S. A."),
    ("DE LA CRUZ, A.G.", "De la Cruz, A.G."),
    ("BOB'S BAKERY", "Bob's Bakery"),
    ("O'BRIEN & SONS, INC.", "O'Brien & Sons Inc"),
])
def test_initials_after_a_comma_and_apostrophes(before, after):
    assert company_name(before) == after


@pytest.mark.parametrize("column", ["provider_name", "Location Name", "dba_name", "nom_installation"])
def test_other_organisation_name_columns_count_as_names(tmp_path, column):
    columns = [column, "city"]
    got = _run(tmp_path, columns, [["Acme Care", "Dhaka"], ["Acme Care", "Sylhet"]],
               _merge(columns, {}, on=[column]))
    assert len(got["review"]) == 2


@pytest.mark.parametrize("names", [
    ["কাল ট্রেডার্স", "কাল ট্রেডার্স", "কিল ট্রেডার্স"],  # only a vowel sign differs
    ["राम Ltd", "राम Ltd", "रोम Ltd"],
    ["C++ Ltd", "C++ Ltd", "C# Ltd"],
    ["A+ Care", "A+ Care", "A Care"],
    ["***", "***", "???"],
])
def test_company_group_keeps_vowel_signs_and_symbols_apart(names):
    assert consolidate(dict(enumerate(names))) == {}


@pytest.mark.parametrize("before, after", [
    ("BEGUM,MOSAMMAT S.", "Begum,Mosammat S."),
    ("DOE,JANE;ROE,RICK", "Doe,Jane;Roe,Rick"),
    ("SMITH,J.C.", "Smith,J.C."),
    ("O'NEIL,PAT", "O'Neil,Pat"),
])
def test_comma_without_a_space_does_not_lower_the_next_name(before, after):
    assert company_name(before) == after
    assert name_case(before) == after


@pytest.mark.parametrize("before, after", [
    ("(J.C.) SMITH", "(J.C.) Smith"),
    ("J.C.'S PIZZA", "J.C.'s Pizza"),
])
def test_person_name_case_keeps_dotted_initials(before, after):
    assert name_case(before) == after


@pytest.mark.parametrize("column", [
    "BusinessName", "LocationName", "contactName", "DBAName", "Business Name 2", "name_1",
    "Name of Provider", "Contact", "Customer", "Owner", "Licensee", "Provider",
])
def test_more_name_headers_are_not_merged_on_name_alone(tmp_path, column):
    columns = [column, "city"]
    got = _run(tmp_path, columns, [["Acme Care", "Dhaka"], ["Acme Care", "Sylhet"]],
               _merge(columns, {}, on=[column], on_conflict="keep"))
    assert (len(got["cleaned"]), len(got["review"])) == (0, 2)


@pytest.mark.parametrize("column", [
    "RecordID", "CustomerId", "AccountNo", "LicenseNumber", "record-id", "Account.No", "ID#", "uuid",
])
def test_spaces_in_identifiers_are_never_touched(tmp_path, column):
    got = _run(tmp_path, [column, "note"], [["A  1", "x  y"]], {"columns": {"note": {}}})
    row = got["cleaned"].iloc[0]
    assert (row[column], row["note"]) == ("A  1", "x y")
