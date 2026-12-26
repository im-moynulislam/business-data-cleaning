"""Matching file columns to the settings."""

import pytest

import cleaner.api as cc


def test_headers_match_by_alias_and_capitals():
    settings = {"columns": {"quantity": {"aliases": ["qty"]}, "unit_price": {},
                            "note": {"required_column": False}, "sku": {}}}
    mapping, missing = cc.match_columns(["QTY", "Unit Price"], settings)
    assert mapping == {"QTY": "quantity", "Unit Price": "unit_price"}
    assert missing == ["sku"]


def test_detect_built_in_type():
    assert cc.detect_type(["order_id", "product", "qty", "price"]) == "sales"
    assert cc.detect_type(["customer_id", "name", "email"]) == "customers"
    with pytest.raises(cc.CleanerError):
        cc.detect_type(["abc"])


def test_missing_column_stops(clean):
    with pytest.raises(cc.CleanerError):
        clean(["a"], [["1"]], {"b": {}})


def test_reserved_column_name_stops(clean):
    with pytest.raises(cc.CleanerError):
        clean(["_flags"], [["1"]], {"_flags": {}})
