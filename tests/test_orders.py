"""Orders and sales: phone, ids, dates, discounts, reference lists, row rules, report."""

import pandas as pd
import pytest

import cleaner.api as cc
from helpers import write_csv


def vals(result, column="v"):
    table = pd.concat([result["cleaned"], result["review"]])
    return [str(x) for x in table.sort_values("_source_row")[column].tolist()]


@pytest.mark.parametrize("raw,expected", [
    ("+8801712345678", "01712345678"), ("8801712345678", "01712345678"),
    ("008801712345678", "01712345678"), ("1712345678", "01712345678"),
    ("1712345678.0", "01712345678"), ("017-1234 5678", "01712345678"),
    ("০১৭১২৩৪৫৬৭৮", "01712345678"),
])
def test_phone_bd_forms(clean, raw, expected):
    r = clean(["id", "v"], [["1", raw]], {"v": {"phone": "bd", "invalid": "review"}})
    assert vals(r) == [expected] and len(r["cleaned"]) == 1


@pytest.mark.parametrize("raw", ["01776A88768", "016959827", "1.40722E+09", "02123456789"])
def test_phone_bd_bad_goes_to_review(clean, raw):
    r = clean(["id", "v"], [["1", raw]], {"v": {"phone": "bd", "invalid": "review"}})
    assert len(r["review"]) == 1 and len(r["cleaned"]) == 0


@pytest.mark.parametrize("raw,expected", [("ORD-7", "ORD-000007"), ("ord 123", "ORD-000123"),
                                          ("101116", "ORD-101116"), ("ORD-101116", "ORD-101116")])
def test_id_format(clean, raw, expected):
    r = clean(["id", "v"], [["1", raw]], {"v": {"id_format": {"prefix": "ORD-", "digits": 6}, "invalid": "review"}})
    assert vals(r) == [expected]


def test_id_format_invalid(clean):
    r = clean(["id", "v"], [["1", "XYZ"]], {"v": {"id_format": {"prefix": "ORD-", "digits": 6}, "invalid": "review"}})
    assert len(r["review"]) == 1


@pytest.mark.parametrize("raw,expected", [("১২৩", "123"), ("1.25k", "1250"), ("2k", "2000"), ("1500.0", "1500")])
def test_number_forms(clean, raw, expected):
    r = clean(["id", "v"], [["1", raw]], {"v": {"type": "whole_number", "invalid": "review"}})
    assert vals(r) == [expected]


def test_number_words(clean):
    r = clean(["id", "v"], [["1", "two"]], {"v": {"type": "number", "words": True, "invalid": "review"}})
    assert vals(r) == ["2"]


@pytest.mark.parametrize("raw,expected", [
    ("15/03/2025 02:30 PM", "2025-03-15 14:30:00"), ("15/03/2025, 9:05 AM", "2025-03-15 09:05:00"),
    ("2025-03-15 14:30:00", "2025-03-15 14:30:00"), ("2025-03-15 00:00:00", "2025-03-15"),
    ("15/03/2025", "2025-03-15"),
])
def test_keep_time(clean, raw, expected):
    r = clean(["id", "v"], [["1", raw]], {"v": {"type": "date", "standardise": True, "keep_time": True,
                                               "date_formats": ["%d/%m/%Y"], "invalid": "review"}})
    assert vals(r) == [expected]


def test_strip_time_still_works(clean):
    r = clean(["id", "v"], [["1", "15/03/2025 02:30 PM"]], {"v": {"type": "date", "standardise": True, "strip_time": True,
                                                                 "date_formats": ["%d/%m/%Y"], "invalid": "review"}})
    assert vals(r) == ["2025-03-15"]


def test_excel_serial_date(clean):
    r = clean(["id", "v"], [["1", "45672"]], {"v": {"type": "date", "standardise": True, "excel_dates": True, "invalid": "review"}})
    assert vals(r) == ["2025-01-15"]


def test_excel_serial_needs_switch(clean):
    r = clean(["id", "v"], [["1", "45672"]], {"v": {"type": "date", "standardise": True, "invalid": "review"}})
    assert len(r["review"]) == 1


@pytest.mark.parametrize("raw", ["#N/A", "#REF!", "#VALUE!", "#DIV/0!"])
def test_excel_errors_are_blank(clean, raw):
    r = clean(["id", "v"], [["1", raw]], {"v": {"missing": "review"}})
    assert len(r["review"]) == 1


def test_default_value(clean):
    r = clean(["id", "v"], [["1", ""], ["2", "nil"]], {"v": {"type": "number", "default": "0", "null_words": ["nil"]}})
    assert vals(r) == ["0", "0"]


def test_per_column_null_words(clean):
    r = clean(["id", "v"], [["1", "unknown"]], {"v": {"null_words": ["unknown"], "missing": "review"}})
    assert len(r["review"]) == 1


@pytest.mark.parametrize("raw,expected", [("10%", "100"), ("10 percent", "100"), ("0.1", "100"), ("50", "50")])
def test_percent_of(clean, raw, expected):
    r = clean(["id", "q", "p", "v"], [["1", "2", "500", raw]],
              {"q": {"type": "number"}, "p": {"type": "number"},
               "v": {"type": "number", "percent_of": {"columns": ["q", "p"], "fractions": True, "round_to": 0}}})
    assert vals(r) == [expected]


def test_email_domain_typo(clean):
    r = clean(["id", "v"], [["1", "a@gmial.com"], ["2", "b@gmail.com"]],
              {"v": {"type": "email", "email_domains": ["gmail.com"]}})
    assert vals(r) == ["a@gmail.com", "b@gmail.com"]


def test_integer_if_whole(clean, tmp_path):
    r = clean(["id", "v"], [["1", "5.00"], ["2", "7"]], {"v": {"type": "number", "integer_if_whole": True}})
    assert vals(r) == ["5", "7"]


def write_ref(tmp_path):
    return write_csv(tmp_path / "ref.csv", ["sku", "name", "price"],
                     [["S1", "Red Shirt", "500"], ["S2", "Blue Cap", "300"]])


def ref_settings(tmp_path, **extra):
    write_ref(tmp_path)
    return {"v": {}, "sku": {}, "name": {}, "price": {"type": "number"}}, {
        "reference": {"file": str(tmp_path / "ref.csv"), "key": "sku", "columns": {"name": "name", "price": "price"},
                      "fill_key_from": "name", "check": {"price": "review"}, "unknown_key": "review"}, **extra}


def run_ref(clean, tmp_path, rows):
    columns, extra = ref_settings(tmp_path)
    return clean(["id", "v", "sku", "name", "price"], rows, columns, **extra)


def test_reference_fills_sku_from_name(clean, tmp_path):
    r = run_ref(clean, tmp_path, [["1", "x", "", "Red Shirt", "500"]])
    assert r["cleaned"]["sku"].tolist() == ["S1"]


def test_reference_price_mismatch_goes_to_review(clean, tmp_path):
    r = run_ref(clean, tmp_path, [["1", "x", "S1", "Red Shirt", "5000"]])
    assert len(r["review"]) == 1 and "list" in r["review"]["_review_reason"].iloc[0]


def test_reference_unknown_key(clean, tmp_path):
    r = run_ref(clean, tmp_path, [["1", "x", "S9", "Red Shirt", "500"]])
    assert len(r["review"]) == 1


def test_reference_ok_row_is_clean(clean, tmp_path):
    r = run_ref(clean, tmp_path, [["1", "x", "s2", "Blue Cap", "300"]])
    assert len(r["cleaned"]) == 1 and r["cleaned"]["sku"].iloc[0] == "S2"


def test_reference_missing_file_is_refused(clean, tmp_path):
    with pytest.raises(cc.CleanerError):
        clean(["id", "sku"], [["1", "S1"]], {"sku": {}}, reference={"file": "nope.csv", "key": "sku", "columns": {}})


def rules(clean, rows, checks, header=("id", "a", "b", "t", "s", "d"), cols=None):
    cols = cols or {c: {} for c in header[1:]}
    return clean(list(header), rows, cols, checks=checks)


def test_calc_rule(clean):
    cols = {"a": {"type": "number"}, "b": {"type": "number"}, "t": {"type": "number"}}
    chk = [{"type": "calc", "target": "t", "formulas": ["a * b"], "reason": "Total does not match"}]
    r = clean(["id", "a", "b", "t"], [["1", "2", "5", "10"], ["2", "2", "5", "11"]], cols, checks=chk)
    assert len(r["cleaned"]) == 1 and len(r["review"]) == 1


def test_calc_rule_rejects_unsafe_formula(clean):
    cols = {"a": {"type": "number"}, "t": {"type": "number"}}
    with pytest.raises(cc.CleanerError):
        clean(["id", "a", "t"], [["1", "1", "1"]], cols,
              checks=[{"type": "calc", "target": "t", "formulas": ["__import__('os').system('x')"]}])


def test_date_order_rule(clean):
    cols = {"a": {"type": "date", "standardise": True}, "b": {"type": "date", "standardise": True}}
    chk = [{"type": "date_order", "first": "a", "then": "b", "reason": "Delivered before ordered"}]
    r = clean(["id", "a", "b"], [["1", "2025-01-02", "2025-01-03"], ["2", "2025-01-05", "2025-01-03"]], cols, checks=chk)
    assert len(r["cleaned"]) == 1 and len(r["review"]) == 1


def test_date_range_rule(clean):
    cols = {"a": {"type": "date", "standardise": True}}
    chk = [{"type": "date_range", "column": "a", "max": "2026-01-05", "reason": "Future"}]
    r = clean(["id", "a"], [["1", "2025-01-02"], ["2", "2026-02-01"]], cols, checks=chk)
    assert len(r["cleaned"]) == 1 and len(r["review"]) == 1


def test_conditional_rule(clean):
    chk = [{"type": "conditional", "if": {"s": "Delivered"}, "then": {"d": "filled", "t": ["Paid"]}, "reason": "Incomplete"}]
    r = rules(clean, [["1", "", "", "Paid", "Delivered", "2025-01-01"], ["2", "", "", "Paid", "Delivered", ""],
                      ["3", "", "", "Pending", "Delivered", "2025-01-01"], ["4", "", "", "x", "Cancelled", ""]], chk)
    assert sorted(r["cleaned"]["id"]) == ["1", "4"] and len(r["review"]) == 2


def test_conditional_not_contains(clean):
    chk = [{"type": "conditional", "if": {"s": "Delivered"}, "then": {"d": {"not_contains": ["returned"]}}, "reason": "Remark"}]
    r = rules(clean, [["1", "", "", "", "Delivered", "customer returned it"], ["2", "", "", "", "Delivered", "fine"]], chk)
    assert len(r["review"]) == 1


def test_group_same_majority(clean):
    chk = [{"type": "group_same", "key": "id", "columns": ["a"], "reason": "disagree"}]
    r = rules(clean, [["1", "X", "", "", "", ""], ["1", "X", "", "", "", ""], ["1", "Y", "", "", "", ""]], chk,
              cols={c: {} for c in ("id", "a", "b", "t", "s", "d")})
    assert len(r["review"]) == 1 and r["review"]["a"].iloc[0] == "Y"


def test_group_same_all_rows(clean):
    chk = [{"type": "group_same", "key": "id", "columns": ["a"], "all_rows": True, "reason": "disagree"}]
    r = rules(clean, [["1", "X", "", "", "", ""], ["1", "X", "", "", "", ""], ["1", "Y", "", "", "", ""]], chk,
              cols={c: {} for c in ("id", "a", "b", "t", "s", "d")})
    assert len(r["review"]) == 3


def test_match_rule_reject(clean):
    chk = [{"type": "match", "any": {"a": ["test"], "b": {"starts_with": ["TEST-"]}}, "action": "reject", "reason": "Test order"}]
    r = rules(clean, [["1", "test", "", "", "", ""], ["2", "x", "TEST-9", "", "", ""], ["3", "x", "y", "", "", ""]], chk)
    assert len(r["cleaned"]) == 1 and len(r["rejected"] if "rejected" in r else r["errors"]) == 2


@pytest.mark.parametrize("bad", [
    {"checks": [{"type": "nope"}]},
    {"checks": [{"type": "calc", "target": "zzz", "formulas": ["a"]}]},
    {"checks": [{"type": "group_same", "key": "id"}]},
    {"checks": "x"},
    {"reference": {"file": "x.csv"}},
    {"summary": "orders"},
])
def test_new_settings_are_validated(clean, bad):
    with pytest.raises(cc.CleanerError):
        clean(["id", "a"], [["1", "2"]], {"a": {}}, **bad)


def test_orders_report(clean):
    cols = {"id": {}, "order_date": {"type": "date", "standardise": True}, "channel": {}, "order_status": {}, "city": {},
            "product_name": {}, "category": {}, "line_total": {"type": "number"}}
    orders = {"date": "order_date", "amount": "line_total", "status": "order_status", "channel": "channel",
              "category": "category", "city": "city", "product": "product_name", "order_id": "id", "quantity": "line_total", "price": "line_total"}
    header = ["id", "order_date", "channel", "order_status", "city", "product_name", "category", "line_total"]
    rows = [["1", "2025-01-01", "Web", "Delivered", "Dhaka", "Cap", "Fashion", "100"],
            ["2", "2025-01-02", "App", "Cancelled", "Dhaka", "Cap", "Fashion", "50"],
            ["3", "2025-02-02", "App", "Returned", "Khulna", "Mug", "Home", "70"]]
    r = clean(header, rows, cols, summary="orders", orders=orders)
    assert r["sales_report"] and "Sales KPIs" in r["sales_report"]


def test_idempotent_second_pass(clean, tmp_path):
    cols = {"p": {"phone": "bd", "invalid": "review"}, "d": {"type": "date", "standardise": True, "keep_time": True,
                                                               "date_formats": ["%d/%m/%Y"]}}
    first = clean(["id", "p", "d"], [["1", "+8801712345678", "15/03/2025 02:30 PM"]], cols)
    second = cc.clean_file(write_csv(tmp_path / "again.csv", ["id", "p", "d"],
                                     first["cleaned"][["id", "p", "d"]].values.tolist()), {"columns": cols}, "t2", tmp_path / "out2")
    assert second["cleaned"][["p", "d"]].values.tolist() == first["cleaned"][["p", "d"]].values.tolist()
