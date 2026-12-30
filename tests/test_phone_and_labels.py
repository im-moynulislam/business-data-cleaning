"""TASK 26: French phone extensions and clearer report wording. All rows here are made up."""

import csv

import pytest

from cleaner.client_report import build_client_report
from cleaner.pipeline import clean_file
from cleaner.report_categories import categorise_text
from cleaner.rules.intl_phone import format_phone, is_valid_phone

MANY = "One row can have more than one reason, so the counts can add up to more than the number of rows."
MAILBOX = "A correctly written email address"


@pytest.mark.parametrize("written", [
    "418 629-5363 poste 201", "418 629-5363, poste 201", "418 629-5363 Poste 201", "418 629-5363 poste201",
    "418 629-5363 post. 201", "418 629-5363 ext 201", "418 629-5363, ext. 201", "418 629-5363 extension 201",
    "418 629-5363 x201", "418 629-5363 #201", "418 629-5363, #201", "418 629-5363 p. 201", "418.629.5363, p. 201",
    "(418) 629-5363 p.201", "+1 418 629-5363 poste 201"])
def test_extensions_in_french_and_english(written):
    got = format_phone(written, "CA")
    assert got == "+14186295363;ext=201" and is_valid_phone(got)


def test_extension_in_the_international_style():
    assert format_phone("418 629-5363 poste 7", "CA", "international") == "+1 418-629-5363;ext=7"


@pytest.mark.parametrize("written", [
    "123 poste 201", "000 000-0000 p. 2", "p. 201", "poste 201", "418 629-5363 poste 1234567",
    "418 629-5363 poste", "418 629-5363 poste 201, 202"])
def test_unsure_numbers_stay_unchanged(written):
    assert format_phone(written, "CA") == written


def test_two_numbers_one_with_an_extension():
    got = format_phone("418 629-5363 poste 2 / 418 629-5364", "CA")
    assert got == "+14186295363;ext=2;+14186295364" and is_valid_phone(got)


@pytest.mark.parametrize("column", ["phone", "telephone1", "Tel", "mobile", "cell", "contact_phone", "telecopieur1",
                                    "Télécopieur", "fax2", "Phone Number", "ContactPhone", "phone_2"])
def test_phone_columns_get_the_phone_label(column):
    assert categorise_text(f"Invalid {column}") == "Invalid phone number"


@pytest.mark.parametrize("column", ["email", "courriel", "courriel2", "contact_email", "E-mail", "Email Address"])
def test_email_columns_get_the_email_label(column):
    assert categorise_text(f"Invalid {column}") == "Invalid email address"


@pytest.mark.parametrize("column", ["hotel", "contact_name", "contact", "cell_count", "excellent"])
def test_other_columns_are_not_phones(column):
    assert categorise_text(f"Invalid {column}") == "Invalid value"


def _report(tmp_path, headers, rows, columns):
    source = tmp_path / "in put é.csv"
    with source.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle).writerows([headers, *rows])
    folder = clean_file(source, {"columns": columns}, "d", output_folder=tmp_path / "out")["folder"]
    return build_client_report(folder).read_text(encoding="utf-8"), folder


def test_report_explains_counts_and_hides_the_email_sentence(tmp_path):
    spec = {"phone": True, "missing": "review"}
    text, folder = _report(tmp_path, ["contact_phone", "telephone1"], [["", ""], ["418 629-5363", "418 629-5364"]],
                           {"contact_phone": spec, "telephone1": spec})
    assert text.count(MANY) == 0  # both reasons share one label, so the row is counted once
    assert MAILBOX not in text and "418" not in text


def test_note_appears_only_where_counts_exceed_rows(tmp_path):
    text, _ = _report(tmp_path, ["contact_phone", "city"], [["", ""], ["418 629-5363", "Laval"]],
                      {"contact_phone": {"missing": "review"}, "city": {"invalid": "reject", "allowed": ["x"]}})
    assert MANY not in text  # one reason in each table


def test_note_appears_when_one_row_has_two_reasons(tmp_path):
    phone = {"phone": "intl", "default_country": "CA", "invalid": "review"}
    text, _ = _report(tmp_path, ["contact_phone", "city"], [["12345", ""]],
                      {"contact_phone": phone, "city": {"missing": "review"}})
    assert text.count(MANY) == 1 and "Invalid phone number" in text and "12345" not in text


@pytest.mark.parametrize("header", ["email", "Courriel", "contact"])
def test_email_sentence_with_an_email_column(tmp_path, header):
    text, _ = _report(tmp_path, [header], [["a@x.example"]], {header: {"type": "email"}})
    assert MAILBOX in text and "a@x.example" not in text
