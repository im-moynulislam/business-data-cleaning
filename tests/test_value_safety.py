"""Tests for TASK 20: never damage a phone, country, or list value (C-06, C-09, C-11)."""

import csv

import pandas as pd
import pytest

from cleaner import exports
from cleaner.pipeline import clean_file
from cleaner.rules.geo import format_country
from cleaner.rules.intl_phone import format_phone, is_valid_phone
from cleaner.rules.phone import bd_phone, split_phone_list


def _run(tmp_path, header, rows, settings):
    """Write a small CSV to tmp_path and run clean_file on it."""
    src = tmp_path / "input.csv"
    with src.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    res = clean_file(src, settings, "demo", tmp_path / "out")
    folder = res["folder"]
    read = lambda name: pd.read_csv(folder / f"demo_{name}.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return {"folder": folder, "cleaned": read("cleaned"), "review": read("review"),
            "errors": read("errors"), "changes": read("changes")}


@pytest.mark.parametrize("raw, expected", [
    ("01711111111 / 01822222222", "01711111111;01822222222"),
    ("01711111111, 01822222222", "01711111111;01822222222"),
    ("01711111111 | 01822222222", "01711111111;01822222222"),
    ("01711111111 or 01822222222", "01711111111;01822222222"),
    ("01711111111; 01822222222", "01711111111;01822222222"),
])
def test_c06_bd_phone_lists_are_cleaned_and_joined(raw, expected):
    assert bd_phone(raw) == expected


def test_c06_phone_invalid_part_keeps_original(tmp_path):
    raw = "01711111111 / 01234567890"  # second number is not a valid BD mobile
    r = _run(tmp_path, ["id", "phone"], [["1", raw]], {"columns": {"id": {}, "phone": {"phone": "bd", "invalid": "review"}}})
    assert len(r["cleaned"]) == 0
    assert r["review"]["phone"].iloc[0] == raw


def test_c06_phone_true_splits_and_logs_change(tmp_path):
    raw = "01711111111 / 01822222222"
    r = _run(tmp_path, ["id", "phone"], [["1", raw]], {"columns": {"id": {}, "phone": {"phone": True}}})
    assert r["cleaned"]["phone"].iloc[0] == "01711111111;01822222222"
    assert len(r["changes"]) == 1


def test_c06_intl_phone_lists_and_extensions():
    assert format_phone("+1 415 555 2671 / +1 415 555 2672") == "+14155552671;+14155552672"
    assert format_phone("+1 415 555 2671 ext 12") == "+14155552671;ext=12"
    assert format_phone("+14155552671;ext=12") == "+14155552671;ext=12"
    assert is_valid_phone("+14155552671;ext=12")
    assert is_valid_phone("+14155552671;+14155552672")
    # Invalid second part keeps the whole original string unchanged.
    assert format_phone("+1 415 555 2671 / +1 415 000 0000") == "+1 415 555 2671 / +1 415 000 0000"


def test_c06_slash_inside_single_number_is_not_split():
    assert split_phone_list("030 / 1234567") is None
    assert split_phone_list("+49 30/1234567") is None
    assert split_phone_list("+14155552671;ext=12") is None


@pytest.mark.parametrize("raw", [
    "a@x.com, b@x.com",
    "a@x.com / b@x.com",
    "a@x.com | b@x.com",
    "a@x.com or b@x.com",
    "a@x.com; b@x.com",
])
def test_c06_email_lists_are_cleaned_and_logged(tmp_path, raw):
    r = _run(tmp_path, ["id", "email"], [["1", raw]],
             {"columns": {"id": {}, "email": {"type": "email", "case": "lower", "invalid": "review"}}})
    assert r["cleaned"]["email"].iloc[0] == "a@x.com;b@x.com"
    assert len(r["changes"]) == 1


def test_c06_email_list_with_invalid_part_stays_unchanged(tmp_path):
    raw = "a@x.com, not-an-email"
    r = _run(tmp_path, ["id", "email"], [["1", raw]],
             {"columns": {"id": {}, "email": {"type": "email", "invalid": "review"}}})
    assert len(r["cleaned"]) == 0
    assert r["review"]["email"].iloc[0] == raw


def test_export_skips_multi_value_email_or_phone_but_keeps_extension(tmp_path):
    rows = [
        ["Ann", "a@x.com;b@x.com", "+14155552671"],
        ["Bob", "b@x.com", "+14155552671;+14155552672"],
        ["Cam", "c@x.com", "+14155552671;ext=12"],
    ]
    r = _run(tmp_path, ["first_name", "email", "phone"], rows,
             {"columns": {"first_name": {}, "email": {"type": "email"}, "phone": {"phone": "intl"}}})
    out = exports.export_run(r["folder"], "hubspot")
    assert out["exported"] == 1 and out["skipped"] == 2
    skipped = pd.read_csv(out["skipped_path"], dtype=str, keep_default_na=False, encoding="utf-8")
    assert list(skipped["skip_reason"]) == ["more than one value: choose one"] * 2


def test_c09_unknown_country_never_uses_default_country(tmp_path):
    rows = [["01711111111", "Untied Kingdom"], ["01711111111", ""]]
    settings = {"columns": {
        "phone": {"phone": "intl", "country_column": "country", "default_country": "BD", "invalid": "flag"},
        "country": {},
    }}
    r = _run(tmp_path, ["phone", "country"], rows, settings)
    assert list(r["cleaned"]["phone"]) == ["01711111111", "+8801711111111"]
    assert list(r["cleaned"]["_flags"]) == ["Invalid phone", ""]


def test_c11_canonical_allows_case_spacing_punct_and_one_letter_typo(tmp_path):
    allowed = ["New", "Qualified", "Interested", "Stationery"]
    rows = [["1", "  new "], ["2", "Stationary"], ["3", "Unqualified"], ["4", "Not Interested"],
            ["5", "Disqualified"], ["6", "Now"]]
    settings = {"columns": {"id": {}, "status": {"canonical": allowed, "allowed": allowed, "invalid": "review"}}}
    r = _run(tmp_path, ["id", "status"], rows, settings)
    assert list(r["cleaned"]["status"]) == ["New", "Stationery"]
    assert list(r["review"]["status"]) == ["Unqualified", "Not Interested", "Disqualified", "Now"]


def test_c11_canonical_blocks_in_and_non_prefixes(tmp_path):
    allowed = ["Active", "Profit"]
    rows = [["1", "Inactive"], ["2", "Non Profit"], ["3", "Nonprofit"], ["4", "active"]]
    settings = {"columns": {"id": {}, "status": {"canonical": allowed, "allowed": allowed, "invalid": "review"}}}
    r = _run(tmp_path, ["id", "status"], rows, settings)
    assert list(r["cleaned"]["status"]) == ["Active"]
    assert list(r["review"]["status"]) == ["Inactive", "Non Profit", "Nonprofit"]


@pytest.mark.parametrize("name, code", [
    ("Frankreich", "FR"), ("Spanien", "ES"), ("Italien", "IT"), ("Niederlande", "NL"),
    ("Belgien", "BE"), ("Polen", "PL"), ("Schweden", "SE"), ("Norwegen", "NO"),
    ("Dänemark", "DK"), ("Griechenland", "GR"), ("Großbritannien", "GB"), ("Grossbritannien", "GB"),
    ("Tschechien", "CZ"), ("Ungarn", "HU"), ("Irland", "IE"), ("Island", "IS"),
    ("Kroatien", "HR"), ("Finnland", "FI"), ("Rumänien", "RO"), ("Weißrussland", "BY"),
])
def test_german_european_country_names(name, code):
    assert format_country(name, "iso2") == code


def test_two_numbers_are_never_glued_and_safe_typos_are_still_fixed():
    from cleaner.rules.column_rules import apply_column_rules
    from cleaner.rules.spelling import closest_canonical_key, spelling_key
    assert apply_column_rules("1234567 / 12345", {"phone": True})[0] == "1234567 / 12345"
    assert apply_column_rules("030 / 1234567", {"phone": True})[0] == "0301234567"
    known = {spelling_key(v): v for v in ("Google Ads", "LinkedIn", "Bags & Accessories", "Kitchen", "Qualified")}
    for wrong, right in (("Googel Ads", "Google Ads"), ("Linked In", "LinkedIn"),
                         ("Bags and Accessories", "Bags & Accessories")):
        assert known[closest_canonical_key(spelling_key(wrong), known)] == right
    for other in ("Kitchenware", "Unqualified"):
        assert closest_canonical_key(spelling_key(other), known) is None


def test_c09_unknown_country_is_flagged_without_an_invalid_setting(tmp_path):
    settings = {"columns": {"phone": {"phone": "intl", "country_column": "country"}, "country": {}}}
    r = _run(tmp_path, ["phone", "country"], [["01711111111", "Narnia"]], settings)
    assert list(r["cleaned"]["phone"]) == ["01711111111"]
    assert list(r["cleaned"]["_flags"]) == ["Country not recognised: phone left unchanged"]
