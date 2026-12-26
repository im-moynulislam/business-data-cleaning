"""Invalid, missing, duplicate and negative values."""

import pandas as pd
import pytest

import cleaner.api as cc
from helpers import one


@pytest.mark.parametrize("spec, value, bad", [
    ({"type": "number"}, "1.5", False), ({"type": "number"}, "x", True),
    ({"type": "number"}, "inf", True),
    ({"type": "whole_number"}, "2", False), ({"type": "whole_number"}, "2.5", True),
    ({"type": "number", "positive": True}, "0", True),
    ({"type": "number", "min": 5}, "5", False), ({"type": "number", "min": 5}, "4", True),
    ({"type": "number", "max": 5}, "6", True),
    ({"type": "email"}, "a@b.co", False), ({"type": "email"}, "a@b", True),
    ({"type": "email"}, "a b@c.com", True),
    ({"type": "date"}, "2026-03-04", False), ({"type": "date"}, "hello", True),
    ({"type": "date", "format": "%d/%m/%Y"}, "2026-03-04", True),
    ({"allowed": ["Dhaka"]}, "dhaka", False), ({"allowed": ["Dhaka"]}, "Khulna", True),
])
def test_invalid_values(spec, value, bad):
    assert bool(cc.find_invalid(pd.Series([value]), spec).iloc[0]) is bad


@pytest.mark.parametrize("action, cleaned, review, rejected, flagged", [
    ("ignore", 1, 0, 0, False), ("flag", 1, 0, 0, True),
    ("review", 0, 1, 0, False), ("reject", 0, 0, 1, False)])
@pytest.mark.parametrize("problem, value", [("missing", ""), ("invalid", "x"), ("negative", "-1")])
def test_every_action(clean, problem, value, action, cleaned, review, rejected, flagged):
    result = one(clean, value, type="number", **{problem: action})
    assert (len(result["cleaned"]), len(result["review"]), len(result["errors"])) == (cleaned, review, rejected)
    if cleaned:
        assert bool(result["cleaned"]["_flags"].iloc[0]) is flagged


def test_reject_wins_over_review(clean):
    result = clean(["a", "b"], [["", ""]], {"a": {"missing": "review"}, "b": {"missing": "reject"}})
    assert len(result["errors"]) == 1 and len(result["review"]) == 0
    assert "Missing a" in result["errors"]["_error_reason"].iloc[0]


@pytest.mark.parametrize("how, first, second, same", [
    ("ignore_case", "Ab  c", "ab c", True), ("exact", "Ab", "ab", False),
    ("digits_only", "017-11", "01711", True), ("ignore_case", "", "", False)])
def test_duplicate_compare(clean, how, first, second, same):
    result = clean(["v", "n"], [[first, "1"], [second, "2"]], {"v": {"duplicate": "reject", "compare": how}})
    assert len(result["errors"]) == int(same)


def test_duplicate_needs_all_group_columns(clean):
    result = clean(["a", "b"], [["1", "x"], ["1", "y"], ["1", "x"]], {"a": {}, "b": {}},
                   duplicate_groups=[{"columns": ["a", "b"], "action": "reject"}])
    assert list(result["errors"]["_source_row"]) == [4]
