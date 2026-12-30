"""Fixed problems, so they never come back."""

import pytest

import cleaner.api as cc
from helpers import entry, entry_stock, first, item


def test_price_with_a_comma_when_column_was_left_as_text(run):
    row = first(entry_stock(run, [entry("10", "1,200")], price_type="text"))
    assert row["Estimated stock value"] == 12000


def test_same_sku_in_different_capitals_is_one_product(run):
    result = entry_stock(run, [entry(sku="SKU1"), entry(sku="sku1")])
    assert len(result["inventory"]) == 1


@pytest.mark.parametrize("raw, expected", [
    ("25 pcs", "25"), ("25pcs", "25"), ("25 PC", "25"), ("1,200 pcs", "1200"), ("7 nos.", "7"),
    ("pcs", "pcs"), ("5 kg", "5 kg"), ("2 pcs 3", "2 pcs 3"),
])
def test_unit_text_after_a_quantity(stock, raw, expected):
    columns = {"qty": {"type": "whole_number", "units": ["pc", "pcs", "nos"]}}
    result = stock([item(qty=raw)], columns)
    shown = (result["cleaned"] if len(result["cleaned"]) else result["review"])["qty"].iloc[0]
    assert str(shown) == expected


@pytest.mark.parametrize("raw, ok", [
    ("2024-07-13 14:08:02", True), ("2024-07-13T14:08:02", True), ("2024-07-13 14:08", True),
    ("2024-07-13T14:08:02Z", True), ("2024-07-13 25:99:99", False), ("13/07/2024 14:08:02", False),
])
def test_time_after_a_date_is_ignored_only_when_asked(raw, ok):
    assert (cc.standard_date(raw, ["%Y-%m-%d"], strip_time=True) is not None) == ok
    assert cc.standard_date("2024-07-13 14:08:02", ["%Y-%m-%d"]) is None


def test_dates_with_dots_and_month_names_can_be_listed(stock):
    columns = {"date": {"type": "date", "standardise": True, "strip_time": True,
                        "date_formats": ["%d.%m.%Y", "%b %d, %Y"]}}
    rows = [item(day="02.11.2024"), item(day="Jul 6, 2024"), item(day="2024-07-13 14:08:02")]
    got = stock(rows, columns)["cleaned"]["date"].tolist()
    assert got == ["2024-11-02", "2024-07-06", "2024-07-13"]


def test_canonical_list_fixes_clear_variants_only(clean):
    columns = {"cat": {"canonical": ["Accessories", "Kitchen", "Stationery"]}}
    rows = [[str(i), v] for i, v in enumerate(
        ["Accessory", "kitchen", "Stationary", "Kitchenware", "Garden", "Accessories", ""])]
    result = clean(["id", "cat"], rows, columns)
    got = dict(zip(result["cleaned"]["id"], result["cleaned"]["cat"]))
    # Task 20 (C-11): only one-letter typos are fixed; a different word ("Accessory", "Kitchenware") stays.
    assert got == {"0": "Accessory", "1": "Kitchen", "2": "Stationery", "3": "Kitchenware",
                   "4": "Garden", "5": "Accessories", "6": ""}


def test_canonical_does_not_guess_between_two_close_values(clean):
    columns = {"x": {"canonical": ["Delta Supply A", "Delta Supply B"]}}
    result = clean(["id", "x"], [["1", "Delta Supply"]], columns)
    assert result["cleaned"]["x"].iloc[0] == "Delta Supply"


def test_canonical_auto_learns_from_common_values(clean):
    rows = [[str(i), "Delta Supply"] for i in range(30)] + [[str(i + 30), "Surma Supply"] for i in range(30)]
    rows += [["90", "Delta Suply"], ["91", "SURMA SUPPLY"], ["92", "Brand New Co"]]
    result = clean(["id", "supplier"], rows, {"supplier": {"canonical": "auto"}})
    got = dict(zip(result["cleaned"]["id"], result["cleaned"]["supplier"]))
    assert (got["90"], got["91"], got["92"]) == ("Delta Supply", "Surma Supply", "Brand New Co")


def test_change_log_has_one_record_per_cell_after_canonical(clean):
    columns = {"cat": {"case": "title", "canonical": ["Accessories"]}}
    rows = [["1", "  accessorie "]]  # a one-letter typo (Task 20, C-11)
    result = clean(["item_id", "cat"], rows, columns)
    log = result["changes"]
    assert len(log) == 1
    assert log["old_value"].iloc[0] == "  accessorie " and log["new_value"].iloc[0] == "Accessories"
    assert log["record_id"].iloc[0] == "1"


def test_bad_canonical_or_units_setting_is_explained():
    for bad in ({"canonical": []}, {"canonical": 5}, {"units": "pcs"}, {"units": [""]}):
        with pytest.raises(cc.CleanerError):
            cc.check_settings({"columns": {"a": bad}})


NAMED = ["sku", "name", "qty", "price", "reorder", "date", "kind", "shop"]


def named_rows(count=6):
    return [item(sku="P1", name="Blue Pen", qty="50", price="10") for _ in range(count)] + \
           [item(sku="P2", name="Red Marker", qty="40", price="20") for _ in range(count)]


def test_product_name_is_changed_to_the_usual_name(stock):
    rows = named_rows() + [item(sku="P1", name="BLUE PEN"), item(sku="P1", name="blue  pen"),
                           item(sku="P1", name="Blue Pne")]
    result = stock(rows, standardise_names=True)
    assert set(result["cleaned"]["name"][result["cleaned"]["sku"] == "P1"]) == {"Blue Pen"}
    assert len(result["changes"][result["changes"]["column"] == "name"]) == 3


def test_name_is_not_changed_to_a_different_product_name(stock):
    rows = named_rows() + [item(sku="P1", name="Red Marker")]
    result = stock(rows, standardise_names=True, sku_name_check="review")
    assert "Red Marker" in result["review"]["name"].tolist()
    assert "does not match" in result["review"]["_review_reason"].iloc[0]


def test_names_are_left_alone_when_the_option_is_off(stock):
    result = stock(named_rows() + [item(sku="P1", name="BLUE PEN")])
    assert "BLUE PEN" in result["cleaned"]["name"].tolist()


def test_sku_that_does_not_fit_the_name_is_reviewed_and_not_counted(stock):
    rows = named_rows() + [item(sku="P2", name="Blue Pen", qty="500")]
    result = stock(rows, sku_name_check="review")
    assert len(result["review"]) == 1
    assert result["review"]["counted_in_stock"].iloc[0] == "No"
    assert result["inventory"].set_index("Product ID").at["P2", "Quantity"] == 240


def test_sku_name_check_flag_keeps_the_record_in_cleaned(stock):
    result = stock(named_rows() + [item(sku="P2", name="Blue Pen")], sku_name_check="flag")
    assert len(result["review"]) == 0
    assert result["cleaned"]["_flags"].str.contains("does not match").sum() == 1


def test_name_used_for_two_products_is_not_called_a_mismatch(stock):
    rows = [item(sku="P1", name="Pen") for _ in range(4)] + [item(sku="P2", name="Pen") for _ in range(4)]
    assert len(stock(rows, sku_name_check="review")["review"]) == 0


def test_missing_sku_is_filled_even_if_one_record_has_a_wrong_sku(stock):
    rows = named_rows() + [item(sku="P2", name="Blue Pen"), item(sku="", name="Blue Pen")]
    exact = stock(rows, fill_sku=True)
    assert "" in exact["review"]["sku"].tolist() or "" in exact["cleaned"]["sku"].tolist()
    result = stock(rows, fill_sku=True, fill_sku_majority=True)
    assert "" not in result["cleaned"]["sku"].tolist() + result["review"]["sku"].tolist()


def test_missing_sku_is_not_guessed_when_names_are_split_evenly(stock):
    rows = [item(sku="P1", name="Pen") for _ in range(3)] + [item(sku="P2", name="Pen") for _ in range(3)]
    result = stock(rows + [item(sku="", name="Pen")], fill_sku=True, fill_sku_majority=True)
    assert "" in (result["cleaned"]["sku"].tolist() + result["review"]["sku"].tolist())


def test_unusually_big_quantity_is_reviewed_and_not_counted(stock):
    rows = [item(qty=q) for q in ("10", "12", "9", "11", "10")] + [item(qty="100")]
    result = stock(rows, outlier_ratio=5)
    assert len(result["review"]) == 1 and "much bigger" in result["review"]["_review_reason"].iloc[0]
    assert result["inventory"].iloc[0]["Quantity"] == 52


def test_outlier_needs_five_records_and_ignores_small_values(stock):
    few = [item(qty=q) for q in ("10", "12", "100")]
    assert len(stock(few, outlier_ratio=5)["review"]) == 0
    small = [item(qty=q) for q in ("100", "120", "90", "110", "100", "3")]
    assert len(stock(small, outlier_ratio=5)["review"]) == 0


def test_outlier_flag_keeps_the_record_and_its_stock(stock):
    rows = [item(qty=q) for q in ("10", "12", "9", "11", "10", "100")]
    result = stock(rows, outlier_ratio=5, outlier_action="flag")
    assert len(result["review"]) == 0 and result["inventory"].iloc[0]["Quantity"] == 152


def test_unusual_price_is_not_used_in_the_value(stock):
    rows = [item(price=p) for p in ("10", "11", "10", "9", "10")] + [item(price="1000")]
    result = stock(rows, outlier_ratio=5)
    row = result["inventory"].iloc[0]
    assert row["Weighted average price"] == pytest.approx(10.0) and row["Quantity"] == 60


def test_repeated_record_is_counted_once_when_asked(stock):
    rows = [item(qty="10"), item(qty="10"), item(qty="10", day="2026-01-02")]
    assert stock(rows)["inventory"].iloc[0]["Quantity"] == 30
    result = stock(rows, duplicate_entries="count_once")
    assert result["inventory"].iloc[0]["Quantity"] == 20


def test_repeated_record_is_found_even_if_written_differently(stock):
    rows = [item(qty="10", price="5"), item(qty="10.0", price="5.00")]
    assert stock(rows, duplicate_entries="count_once")["inventory"].iloc[0]["Quantity"] == 10


def test_bad_new_inventory_settings_are_explained():
    base = {"sku": "a", "quantity": "b"}
    for extra in ({"outlier_ratio": 1}, {"outlier_ratio": "5"}, {"outlier_ratio": True},
                  {"duplicate_entries": "once"}, {"sku_name_check": "reject"}, {"sku_name_check": "maybe"},
                  {"outlier_action": "reject"}):
        with pytest.raises(cc.CleanerError):
            cc.check_inventory_settings({"inventory": {**base, **extra}})


def test_new_options_work_together_on_a_messy_file(stock):
    rows = [item(sku="P1", name="Blue Pen", qty="50", day=f"2026-01-0{d}") for d in range(1, 7)] + \
           [item(sku="P2", name="Red Marker", qty="40", price="20", day=f"2026-01-0{d}") for d in range(1, 7)] + [
        item(sku="P1", name="BLUE PEN", qty="60 pcs", day="2026-01-07"),
        item(sku="", name="blue pen", qty="50", day="2026-01-08"),
        item(sku="P1", name="Blue Pen", qty="500", day="2026-01-09"),
        item(sku="P2", name="Blue Pen", qty="50", day="2026-01-10"),
        item(sku="P1", name="Blue Pen", qty="50", day="2026-01-01 10:30:00")]
    columns = {"qty": {"type": "whole_number", "units": ["pcs"]},
               "date": {"type": "date", "standardise": True, "strip_time": True}}
    result = stock(rows, columns, standardise_names=True, fill_sku=True, fill_sku_majority=True,
                   sku_name_check="review", outlier_ratio=5, duplicate_entries="count_once")
    total = len(result["cleaned"]) + len(result["review"]) + len(result["errors"])
    assert total == len(rows)
    inv = result["inventory"].set_index("Product ID")
    assert inv.at["P1", "Quantity"] == 6 * 50 + 60 + 50 and inv.at["P2", "Quantity"] == 240
    assert len(result["review"]) == 2
    assert set(result["cleaned"]["name"][result["cleaned"]["sku"] == "P1"]) == {"Blue Pen"}
