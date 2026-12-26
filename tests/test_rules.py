"""Automatic fixes of single cells."""

import pytest

import cleaner.api as cc
from helpers import one, value_of


@pytest.mark.parametrize("before, after", [
    ("1200", "1200"), ("1,200", "1200"), ("1,20,000", "120000"), ("$1,200.50", "1200.50"),
    ("Tk 50", "50"), ("৳50", "50"), ("500/-", "500"), ("-$5", "-5"),
    ("12,34", "12,34"), ("abc", "abc"), ("5 pcs", "5 pcs")])
def test_number_reading(before, after):
    assert cc.read_number_text(before) == after


@pytest.mark.parametrize("before, after", [
    ("2026-03-04", "2026-03-04"), ("04/03/2026", "2026-03-04"), ("4.3.2026", "2026-03-04"),
    ("4 March 2026", "2026-03-04"), ("Mar 4, 2026", "2026-03-04"),
    ("2026-03-04 00:00:00", "2026-03-04"), ("29/02/2028", "2028-02-29"),
    ("29/02/2026", None), ("13/13/2026", None), ("yesterday", None)])
def test_date_reading(before, after):
    assert cc.standard_date(before) == after


@pytest.mark.parametrize("spec, before, after", [
    ({"case": "title"}, "  md.  abdul-karim ", "Md. Abdul-Karim"),
    ({"case": "upper"}, "ab", "AB"),
    ({"case": "lower"}, "AB", "ab"),
    ({"phone": True}, "+880 (171) 111-1111", "+8801711111111"),
    ({"phone": True}, "call me", "call me"),
    ({"replace": {"ctg": "Chattogram"}}, "CTG", "Chattogram"),
    ({}, "  x  ", "x"),
])
def test_text_fixes(clean, spec, before, after):
    assert value_of(one(clean, before, **spec)) == after


@pytest.mark.parametrize("word", ["n/a", "NULL", "None", "nan", "-", "#N/A"])
def test_empty_words(clean, word):
    assert value_of(one(clean, word)) == ""


def test_na_is_kept_and_client_words_work(clean):
    assert value_of(one(clean, "NA")) == "NA"
    result = clean(["v"], [["nil"]], {"v": {}}, null_words=["nil"])
    assert result["cleaned"]["v"].iloc[0] == ""


def test_change_log(clean):
    log = clean(["order_id", "v"], [["A1", " x "]], {"v": {}})["changes"]
    assert log.values.tolist() == [[2, "A1", "v", " x ", "x", "trimmed spaces", "Cleaned file"]]
