"""The stock report."""

import random

import pytest

import cleaner.api as cc
from helpers import item, one, value_of


@pytest.mark.parametrize("column_type", ["text", "number", "whole_number", "email", "date"])
def test_stock_numbers_are_read_whatever_the_column_type(stock, column_type):
    columns = {n: {"type": column_type} for n in ["qty", "price", "reorder"]}
    row = stock([item(qty="1,200", price="Tk 2", reorder="1,000")], columns)["inventory"].iloc[0]
    assert (row["Quantity"], row["Estimated stock value"], row["Reorder level"]) == (1200, 2400, 1000)


@pytest.mark.parametrize("field", ["qty", "price", "reorder"])
def test_unreadable_stock_number_is_never_silent(stock, field):
    result = stock([item(**{field: "fifty"})], {"qty": {"type": "text"}})
    assert len(result["review"]) == 1
    assert f"Invalid {field}" in result["review"]["_review_reason"].iloc[0]


def test_chosen_reject_is_respected(stock):
    assert len(stock([item(qty="x")], {"qty": {"invalid": "reject"}})["errors"]) == 1


def test_settings_are_not_changed_by_a_run(clean):
    settings = {"qty": {"type": "text"}}
    clean(["sku", "qty"], [["A", "1"]], settings, inventory={"sku": "sku", "quantity": "qty"})
    assert settings == {"qty": {"type": "text"}}


def test_capitals_and_spaces_do_not_split_products(stock):
    result = stock([item("Ab 1", shop="Dhaka"), item("AB  1", shop="DHAKA")], group_by=["shop"])
    assert len(result["inventory"]) == 1
    assert result["inventory"]["Product ID"].iloc[0] == "Ab 1"
    assert result["inventory"]["Quantity"].iloc[0] == 20


def test_missing_sku_is_filled_when_only_capitals_differ(stock):
    result = stock([item("ab"), item("AB"), item("")], fill_sku=True)
    assert result["inventory"]["Quantity"].iloc[0] == 30


@pytest.mark.parametrize("qty, status", [
    ("0", "Out of stock"), ("2", "Below reorder"), ("3", "Not below"), ("9", "Not below")])
def test_status(stock, qty, status):
    assert stock([item(qty=qty)])["inventory"]["Status"].iloc[0].startswith(status)


def test_more_out_than_in(stock):
    result = stock([item(qty="1", kind="in"), item(qty="5", kind="out")], rows_are="movements", direction="type")
    assert result["inventory"]["Status"].iloc[0] == "Check: stock is below zero"


def test_signed_movements(stock):
    assert stock([item(qty="10"), item(qty="-4")], rows_are="movements")["inventory"]["Quantity"].iloc[0] == 6


def test_no_value_and_no_price_column(stock):
    assert "Estimated stock value" not in stock([item()], valuation="none")["inventory"]


@pytest.mark.parametrize("seed", range(25))
def test_random_movements_match_a_separate_calculation(stock, seed):
    rng = random.Random(seed)
    expected, rows = {}, []
    for _ in range(200):
        sku, qty, kind = rng.choice(["A", "B", "C"]), rng.randint(1, 5000), rng.choice(["in", "out"])
        expected[sku] = expected.get(sku, 0) + (qty if kind == "in" else -qty)
        spelled = rng.choice([sku, sku.lower(), f" {sku} "])
        rows.append(item(spelled, rng.choice([str(qty), f"{qty:,}", f" {qty} "]), kind=kind))
    table = stock(rows, rows_are="movements", direction="type")["inventory"]
    assert {r["Product ID"].upper(): r["Quantity"] for _, r in table.iterrows()} == expected


@pytest.mark.parametrize("seed", range(25))
def test_random_messy_files_never_lose_a_row(clean, seed):
    rng = random.Random(seed)
    junk = ["", " ", "1", "-1", "1,000", "x", "n/a", "=A1", "ঢাকা", "a@b.com", "31/02/2026"]
    rows = [[rng.choice(junk) for _ in range(3)] for _ in range(100)]
    action = lambda: rng.choice(cc.ACTIONS)
    columns = {n: {"type": rng.choice(cc.TYPES), "missing": action(), "invalid": action(),
                   "duplicate": action(), "negative": action()} for n in "abc"}
    result = clean(list("abc"), rows, columns)
    kept = [row for name in ["cleaned", "review", "errors"] for row in result[name]["_source_row"]]
    assert sorted(kept) == list(range(2, 102))


def test_large_file(clean):
    result = clean(["id"], [[str(i)] for i in range(20000)], {"id": {"duplicate": "review"}})
    assert len(result["cleaned"]) == 20000


@pytest.mark.parametrize("written", ["abc traders", "ABC TRADERS", " Abc  Traders ", "abc\ttraders"])
def test_replacement_ignores_capitals_and_extra_spaces(clean, written):
    assert value_of(one(clean, written, replace={"abc traders": "ABC Traders"})) == "ABC Traders"


@pytest.mark.parametrize("prices, rules, state", [
    (["5", "5"], {}, "Complete"),
    (["5", ""], {}, "Incomplete"),
    (["5", ""], {"missing_price": "exclude"}, "Incomplete"),
    (["5", ""], {"missing_price": "average"}, "Complete (some prices estimated)"),
    (["", ""], {}, "Not valued"),
])
def test_valuation_status(stock, prices, rules, state):
    table = stock([item(price=p) for p in prices], **rules)["inventory"]
    assert table["Valuation status"].iloc[0] == state
