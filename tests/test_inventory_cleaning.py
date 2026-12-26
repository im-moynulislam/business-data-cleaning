"""Inventory files: units, dates, spelling, SKU and name checks, outliers."""

import pytest

from helpers import entry, entry_stock, first


TWO = [entry("10", "100", reorder="50"), entry("30", "200", date="2026-02-01", reorder="45")]


def test_quantities_are_added(run):
    assert first(entry_stock(run, TWO))["Quantity"] == 40


def test_weighted_average_price(run):
    assert first(entry_stock(run, TWO))["Weighted average price"] == 175


def test_latest_price(run):
    assert first(entry_stock(run, TWO, valuation="latest"))["Estimated stock value"] == 8000


def test_units_without_a_price_are_not_valued(run):
    row = first(entry_stock(run, [entry("10", "100"), entry("5", "")]))
    assert row["Quantity"] == 15
    assert row["Units valued"] == 10
    assert row["Estimated stock value"] == 1000


@pytest.mark.parametrize("choice, quantity, value", [
    ("average", 15, 1500),
    ("exclude", 10, 1000),
])
def test_other_missing_price_choices(run, choice, quantity, value):
    row = first(entry_stock(run, [entry("10", "100"), entry("5", "")], missing_price=choice))
    assert (row["Quantity"], row["Estimated stock value"]) == (quantity, value)


@pytest.mark.parametrize("choice, quantity", [("exclude", 10), ("subtract", 6)])
def test_negative_quantities(run, choice, quantity):
    assert first(entry_stock(run, [entry("10"), entry("-4")], negative=choice))["Quantity"] == quantity


def test_latest_reorder_level(run):
    assert first(entry_stock(run, TWO))["Reorder level"] == 45


def test_highest_reorder_level(run):
    assert first(entry_stock(run, TWO, reorder_rule="highest"))["Reorder level"] == 50


@pytest.mark.parametrize("level, rule, start", [
    (41, "below", "Below"),
    (40, "below", "Not below"),
    (40, "at_or_below", "Below"),
    (39, "at_or_below", "Not below"),
])
def test_restocking_boundaries(run, level, rule, start):
    row = first(entry_stock(run, TWO, reorder_rule="fixed", fixed_level=level, low_when=rule))
    assert row["Status"].startswith(start)


def test_stock_entries_are_never_called_verified(run):
    result = entry_stock(run, TWO)
    assert "not verified" in first(result)["Status"]
    assert "not a verified" in result["summary"]["Restocking Note"].iloc[0]


def test_stock_counts_use_only_the_latest(run):
    assert first(entry_stock(run, TWO, rows_are="counts"))["Quantity"] == 30


def test_conflicting_counts_are_not_guessed(run):
    row = first(entry_stock(run, [entry("10"), entry("30")], rows_are="counts"))
    assert row["Status"] == "Check: different counts on the same date"


def test_stock_in_minus_stock_out(run):
    rows = [entry("100", kind="Purchase"), entry("30", kind="Sold")]
    assert first(entry_stock(run, rows, rows_are="movements", direction="type"))["Quantity"] == 70


def test_unknown_movement_is_not_counted(run):
    rows = [entry("10"), entry("9", kind="mystery")]
    assert first(entry_stock(run, rows, rows_are="movements", direction="type"))["Quantity"] == 10


def test_stock_per_warehouse(run):
    rows = [entry("10"), entry("30", place="Sylhet")]
    assert list(entry_stock(run, rows, group_by=["warehouse"])["inventory"]["Quantity"]) == [10, 30]


def test_review_records_can_be_left_out(run):
    rows = [entry("10"), entry("5", "")]
    assert first(entry_stock(run, rows, count_review=False))["Quantity"] == 10


def test_missing_sku_is_filled_from_the_name(run):
    assert first(entry_stock(run, [entry(), entry(sku="")], fill_sku=True))["Quantity"] == 20


def test_missing_sku_is_not_guessed_if_two_skus_share_a_name(run):
    result = entry_stock(run, [entry(), entry(sku="B"), entry(sku="")], fill_sku=True)
    assert result["inventory"]["Quantity"].sum() == 20
