"""All-round tests for the data cleaner.

Run:   python test_full.py          (or: python -m pytest test_full.py -v)

Everything happens in temporary folders. Your clients/ and output/ are not touched.
"""

import csv
import json
import random
import sys
from datetime import date, datetime
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

import clean_csv as cc

HERE = Path(__file__).resolve().parent


@pytest.fixture(autouse=True)
def safe_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(cc, "CLIENTS_DIR", tmp_path / "clients")
    monkeypatch.setattr(cc, "BASE_DIR", tmp_path)


def write_csv(path, header, rows, encoding="utf-8"):
    with open(path, "w", newline="", encoding=encoding) as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    return path


@pytest.fixture
def clean(tmp_path):
    def _clean(header, rows, columns, **extra):
        path = write_csv(tmp_path / "in.csv", header, rows)
        return cc.clean_file(path, {"columns": columns, **extra}, "t", tmp_path / "out")
    return _clean


def one(clean, value, **spec):
    """Clean a single cell and return the whole result."""
    return clean(["id", "v"], [["1", value]], {"v": spec})


def value_of(result):
    table = result["cleaned"] if len(result["cleaned"]) else result["review"]
    return table["v"].iloc[0]


# ---------------------------------------------------------------- settings

@pytest.mark.parametrize("settings", [
    {},
    {"columns": {}},
    {"columns": {"a": {"type": "txt"}}},
    {"columns": {"a": {"case": "Title"}}},
    {"columns": {"a": {"compare": "same"}}},
    {"columns": {"a": {"missing": "rejct"}}},
    {"columns": {"a": {"negative": "delete"}}},
    {"columns": {"a": {}}, "duplicate_groups": [{"columns": ["b"]}]},
    {"columns": {"a": {}}, "duplicate_groups": [{"columns": ["a"], "action": "x"}]},
    {"columns": {"a": {}}, "summary": "stock"},
    {"columns": {"a": {}}, "inventory": {"sku": "a"}},
    {"columns": {"a": {}}, "inventory": {"sku": "a", "quantity": "a", "rows_are": "x"}},
    {"columns": {"a": {}}, "inventory": {"sku": "a", "quantity": "a", "rows_are": "counts"}},
    {"columns": {"a": {}}, "inventory": {"sku": "a", "quantity": "a", "reorder_rule": "fixed"}},
])
def test_bad_settings_are_refused(settings):
    with pytest.raises(cc.CleanerError):
        cc.check_settings(settings)


@pytest.mark.parametrize("name, expected", [
    ("Rahim", "rahim"), ("  Rahim & Sons ", "rahim_sons"), ("../../etc", "etc"), ("রহিম", None)])
def test_client_names_are_safe(name, expected):
    result = cc.safe_client_name(name)
    assert "/" not in result and "\\" not in result and "." not in result
    if expected:
        assert result == expected


def test_empty_client_name_is_refused():
    with pytest.raises(cc.CleanerError):
        cc.safe_client_name(" !! ")


def test_save_and_load_client():
    settings = {"columns": {"city": {"replace": {"ঢাকা": "Dhaka"}}}}
    cc.save_client("Rahim", settings)
    assert cc.load_client("rahim") == settings
    assert cc.list_clients() == ["rahim"]


def test_unknown_and_broken_client_files():
    with pytest.raises(cc.CleanerError):
        cc.load_client("nobody")
    cc.CLIENTS_DIR.mkdir(exist_ok=True)
    (cc.CLIENTS_DIR / "bad.json").write_text("{oops", encoding="utf-8")
    with pytest.raises(cc.CleanerError):
        cc.load_client("bad")


# ---------------------------------------------------------------- reading files

@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_encodings(tmp_path, encoding):
    path = write_csv(tmp_path / "a.csv", ["name"], [["José"]], encoding)
    table = cc.read_table(path)
    assert list(table.columns) == ["name"] and table["name"].iloc[0] == "José"


def test_commas_and_new_lines_inside_quotes(tmp_path):
    path = write_csv(tmp_path / "a.csv", ["a", "b"], [["x,y", "line1\nline2"], ["2", "3"]])
    table = cc.read_table(path)
    assert table["a"].iloc[0] == "x,y"
    assert list(table.index) == [2, 4]


@pytest.mark.parametrize("text", [
    "", "a,b\n", "a,\n1,2\n", "a,A\n1,2\n", "a,b\n1\n", "a,b\n1,2,3\n", 'a,b\n"1,2\n'])
def test_broken_files_stop(tmp_path, text):
    path = tmp_path / "a.csv"
    path.write_text(text)
    with pytest.raises(cc.CleanerError):
        cc.read_table(path)


def test_missing_file_and_old_excel(tmp_path):
    with pytest.raises(cc.CleanerError):
        cc.read_table(tmp_path / "no.csv")
    (tmp_path / "old.xls").write_bytes(b"x")
    with pytest.raises(cc.CleanerError):
        cc.read_table(tmp_path / "old.xls")


def make_excel(path):
    book = openpyxl.Workbook()
    first = book.active
    first.title = "One"
    first.append(["sku", None, "qty", "date"])
    first.append(["007", None, 5.0, datetime(2026, 3, 4)])
    first.append([None, None, None, None])
    first.append(["A", None, 2.5, date(2026, 3, 5)])
    book.create_sheet("Two").append(["x"])
    book["Two"].append([1])
    book.save(path)
    return path


def test_excel_values_rows_and_sheets(tmp_path):
    path = make_excel(tmp_path / "a.xlsx")
    table = cc.read_table(path)
    assert list(table.columns) == ["sku", "qty", "date"]
    assert table.values.tolist() == [["007", "5", "2026-03-04"], ["A", "2.5", "2026-03-05"]]
    assert list(table.index) == [2, 4]
    assert cc.read_table(path, "Two")["x"].iloc[0] == "1"
    with pytest.raises(cc.CleanerError):
        cc.read_table(path, "Three")


# ---------------------------------------------------------------- column names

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


# ---------------------------------------------------------------- automatic fixes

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


# ---------------------------------------------------------------- validation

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


# ---------------------------------------------------------------- sales summary and reports

def test_sales_summary(clean):
    result = clean(["product", "quantity", "price"],
                   [["Pen", "2", "10"], ["Bag", "1", "500"], ["Pen", "x", "10"]],
                   {"product": {}, "quantity": {"type": "number"}, "price": {"type": "number"}},
                   summary="sales")
    summary = result["summary"].iloc[0]
    assert summary["Total Revenue"] == 520
    assert summary["Highest Revenue Product"] == "Bag"
    assert summary["Most Units Sold Product"] == "Pen"
    assert summary["Rows Left Out Of Revenue"] == 1


def test_client_total_price_is_not_overwritten(clean):
    result = clean(["product", "quantity", "price", "total_price"], [["Pen", "2", "10", "99"]],
                   {"product": {}, "quantity": {}, "price": {}}, summary="sales")
    row = result["cleaned"].iloc[0]
    assert row["total_price"] == "99" and row["calculated_total_price"] == 20


def test_all_files_are_written_with_prefix(clean):
    result = clean(["v"], [["ঢাকা"]], {"v": {}}, file_prefix="March Job")
    names = {p.name for p in result["folder"].iterdir()}
    assert names == {f"march_job_{n}" for n in
                     ["cleaned.csv", "review.csv", "errors.csv", "changes.csv", "summary.csv", "report.xlsx"]}
    assert "ঢাকা" in (result["folder"] / "march_job_cleaned.csv").read_text(encoding="utf-8-sig")


def test_excel_report_never_runs_client_formulas(clean):
    result = clean(["v"], [["=1+1"], ["a\x01b"]], {"v": {}})
    sheet = openpyxl.load_workbook(result["folder"] / "t_report.xlsx")["Cleaned"]
    assert sheet["B2"].data_type == "s" and sheet["B3"].value == "ab"


# ---------------------------------------------------------------- inventory

STOCK = ["sku", "name", "qty", "price", "reorder", "date", "type", "shop"]


def item(sku="A", qty="10", price="5", reorder="3", day="2026-01-01", kind="in", shop="Dhaka", name="Pen"):
    return [sku, name, qty, price, reorder, day, kind, shop]


@pytest.fixture
def stock(clean):
    def _stock(rows, columns=None, **rules):
        columns = columns or {"date": {"type": "date", "standardise": True}}
        inventory = {"sku": "sku", "name": "name", "quantity": "qty", "price": "price",
                     "reorder": "reorder", "date": "date", **rules}
        return clean(STOCK, rows, columns, inventory=inventory)
    return _stock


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


# ---------------------------------------------------------------- command line

def command(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["clean_csv.py", *map(str, args)])
    cc.main()


def test_command_line(tmp_path, monkeypatch, capsys):
    path = write_csv(tmp_path / "c.csv", ["customer_id", "name", "email"], [["1", "A", "a@b.com"]])
    command(monkeypatch, path, tmp_path / "out")
    assert "Reports saved in" in capsys.readouterr().out
    cc.save_client("rahim", {"columns": {"name": {}}})
    command(monkeypatch, path, tmp_path / "out", "--client", "rahim")
    assert list((tmp_path / "out" / "rahim").iterdir())


def test_command_line_error(tmp_path, monkeypatch, capsys):
    with pytest.raises(SystemExit) as stop:
        command(monkeypatch, tmp_path / "none.csv")
    assert stop.value.code == 1 and "Error:" in capsys.readouterr().out


# ---------------------------------------------------------------- the click form

def form_script(app_path, name, data):
    import io
    import streamlit

    def fake_upload(*args, **kwargs):
        upload = io.BytesIO(data)
        upload.name = name
        return upload

    real = streamlit.file_uploader
    streamlit.file_uploader = fake_upload
    try:
        exec(compile(open(app_path, encoding="utf-8").read(), app_path, "exec"), {"__name__": "__main__"})
    finally:
        streamlit.file_uploader = real


def open_form(data, name="stock.csv"):
    testing = pytest.importorskip("streamlit.testing.v1")
    app = testing.AppTest.from_function(form_script, args=(str(HERE / "app.py"), name, data), default_timeout=60)
    return app.run()


def test_form_inventory_job_with_untouched_types(tmp_path):
    app = open_form(b'sku,qty\nA,"1,200"\nA,5\n')
    assert not app.exception
    app.text_input[0].input("rahim")
    next(c for c in app.checkbox if "inventory report" in c.label).check()
    app.run()
    next(b for b in app.button if "clean the file" in b.label).click()
    app.run()
    assert not app.exception and not app.error
    assert {m.label: m.value for m in app.metric}["Total quantity"] == "1,205"
    saved = json.loads((tmp_path / "clients" / "rahim.json").read_text(encoding="utf-8"))
    assert saved["inventory"]["quantity"] == "qty"


def test_form_needs_a_client_name():
    app = open_form(b"a\n1\n")
    next(b for b in app.button if "clean the file" in b.label).click()
    app.run()
    assert app.error


def test_form_shows_a_broken_file_as_a_message():
    app = open_form(b"a,b\n1\n")
    assert not app.exception and app.error


# =====================================================================
# EARLIER TESTS, including the mistakes your client found
# =====================================================================


@pytest.fixture
def run(tmp_path):
    def _run(header, rows, settings):
        path = tmp_path / "input.csv"
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(rows)
        return cc.clean_file(path, settings, "test", tmp_path / "out")
    return _run


# =====================================================================
# CUSTOMER DATA
# =====================================================================

CUSTOMER_HEADER = ["customer_id", "name", "email", "phone", "city", "amount", "date"]
R = "review"
CUSTOMER = {"columns": {
    "customer_id": {"missing": R, "duplicate": R},
    "name": {"case": "title", "missing": "reject"},
    "email": {"type": "email", "case": "lower", "missing": R, "invalid": R, "duplicate": R},
    "phone": {"phone": True},
    "city": {"case": "title", "replace": {"Chittagong": "Chattogram"}},
    "amount": {"type": "number", "missing": R, "invalid": R, "negative": R},
    "date": {"type": "date", "standardise": True, "missing": R, "invalid": R,
             "date_formats": ["%d/%m/%Y", "%m-%d-%Y", "%d-%b-%Y"]},
}}


def customer(run, **change):
    row = dict(customer_id="C1", name="Rahim", email="r@x.com", phone="01711111111",
               city="Dhaka", amount="100", date="15/03/2026")
    row.update(change)
    return run(CUSTOMER_HEADER, [list(row.values())], CUSTOMER)


def test_good_record_is_cleaned(run):
    assert len(customer(run)["cleaned"]) == 1


@pytest.mark.parametrize("column, before, after", [
    ("name", "  RAHIM   AHMED  ", "Rahim Ahmed"),
    ("email", "  Rahim@X.COM ", "rahim@x.com"),
    ("phone", "017-1111 1111", "01711111111"),
    ("phone", "0134 / 421 / 4969", "01344214969"),
    ("city", "DHAKA", "Dhaka"),
    ("city", "chittagong", "Chattogram"),
    ("date", "03/04/2026", "2026-04-03"),
    ("date", "03-10-2025", "2025-03-10"),
    ("date", "15-Mar-2025", "2025-03-15"),
])
def test_automatic_corrections(run, column, before, after):
    assert customer(run, **{column: before})["cleaned"][column].iloc[0] == after


@pytest.mark.parametrize("column, value, reason", [
    ("customer_id", "", "Missing customer_id"),
    ("email", "", "Missing email"),
    ("email", "not-an-email", "Invalid email"),
    ("email", "two@@x.com", "Invalid email"),
    ("amount", "", "Missing amount"),
    ("amount", "unknown", "Invalid amount"),
    ("amount", "-500", "Negative amount"),
    ("date", "31/02/2026", "Invalid date"),
    ("date", "31/13/2025", "Invalid date"),
    ("date", "not-a-date", "Invalid date"),
])
def test_problems_go_to_review(run, column, value, reason):
    result = customer(run, **{column: value})
    assert len(result["review"]) == 1
    assert reason in result["review"]["_review_reason"].iloc[0]


def test_missing_name_is_rejected_and_kept_as_received(run):
    result = customer(run, name="", email="  UPPER@X.COM ")
    assert len(result["errors"]) == 1
    assert result["errors"]["email"].iloc[0] == "  UPPER@X.COM "


def test_missing_phone_is_accepted(run):
    assert len(customer(run, phone="")["cleaned"]) == 1


def test_all_problems_in_a_record_are_listed(run):
    reason = customer(run, email="", amount="-5", date="nope")["review"]["_review_reason"].iloc[0]
    for problem in ["Missing email", "Negative amount", "Invalid date"]:
        assert problem in reason


@pytest.mark.parametrize("second", [
    ["C1", "Karim", "k@x.com", "018", "Dhaka", "5", "15/03/2026"],
    ["C2", "Karim", "R@X.COM", "018", "Dhaka", "5", "15/03/2026"],
], ids=["same customer ID", "same email in capitals"])
def test_every_row_in_a_duplicate_group_goes_to_review(run, second):
    first = ["C1", "Rahim", "r@x.com", "017", "Dhaka", "5", "15/03/2026"]
    assert len(run(CUSTOMER_HEADER, [first, second], CUSTOMER)["review"]) == 2


def test_corrections_in_review_rows_are_logged(run):
    # The email is missing, so the row goes to review, but the name is still tidied
    # there. A fix that appears in an output file must also appear in the change log.
    result = customer(run, email="", name="  RAHIM  ")
    assert len(result["review"]) == 1
    assert result["review"]["name"].iloc[0] == "Rahim"
    # two fixes: the name, and the date 15/03/2026 -> 2026-03-15
    assert len(result["changes"]) == 2
    assert set(result["changes"]["applied_to"]) == {"Review file"}
    assert result["summary"]["Automatic Fixes"].iloc[0] == 2


def test_rejected_rows_are_never_logged(run):
    result = customer(run, name="", email="  UPPER@X.COM ")
    assert len(result["errors"]) == 1
    assert len(result["changes"]) == 0


# =====================================================================
# FILES THAT COULD GO WRONG
# =====================================================================

def test_extra_comma_stops_the_program(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("a,b\n1,2,\n")
    with pytest.raises(cc.CleanerError):
        cc.read_table(path)


def test_empty_file_stops_the_program(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("")
    with pytest.raises(cc.CleanerError):
        cc.read_table(path)


def test_row_numbers_are_right_after_blank_lines(tmp_path):
    path = tmp_path / "blank.csv"
    path.write_text("a,b\n1,2\n\n\n3,4\n")
    assert list(cc.read_table(path).index) == [2, 5]


def test_bangla_text_survives(run):
    assert customer(run, city="ঢাকা")["cleaned"]["city"].iloc[0] == "ঢাকা"


def test_original_file_is_never_modified(run, tmp_path):
    customer(run, name="  RAHIM  ")
    assert "  RAHIM  " in (tmp_path / "input.csv").read_text()


def test_a_second_run_does_not_overwrite_the_first(run):
    assert customer(run)["folder"] != customer(run)["folder"]


def test_excel_report_has_the_same_rows_as_the_csv_files(run):
    result = customer(run)
    book = openpyxl.load_workbook(result["folder"] / "test_report.xlsx")
    for sheet, table in [("Cleaned", "cleaned"), ("Review", "review"),
                         ("Errors", "errors"), ("Changes", "changes")]:
        assert book[sheet].max_row - 1 == len(result[table])


# =====================================================================
# INVENTORY
# =====================================================================

STOCK_HEADER = ["sku", "name", "qty", "price", "reorder", "date", "type", "warehouse"]


def entry_stock(run, rows, qty_type="number", price_type="number", **rules):
    settings = {
        "columns": {
            "qty": {"type": qty_type, "missing": R, "invalid": R},
            "price": {"type": price_type, "missing": R, "invalid": R},
            "date": {"type": "date", "standardise": True, "missing": R, "invalid": R},
        },
        "inventory": {"sku": "sku", "name": "name", "quantity": "qty", "price": "price",
                      "reorder": "reorder", "date": "date", **rules},
    }
    return run(STOCK_HEADER, rows, settings)


def entry(qty="10", price="100", sku="A", date="2026-01-01", reorder="5", kind="in", place="Dhaka"):
    return [sku, "Pen", qty, price, reorder, date, kind, place]


TWO = [entry("10", "100", reorder="50"), entry("30", "200", date="2026-02-01", reorder="45")]


def first(result):
    return result["inventory"].iloc[0]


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


# =====================================================================
# THE MISTAKES THE CLIENT FOUND, SO THEY NEVER COME BACK
# =====================================================================

MESSY = [
    entry("10", "100", date="15 March 2026"),   # fine
    entry("5", "", date="20/03/2026"),          # review: no price, but the date is valid
    entry("5", "", sku="", date="nonsense"),    # review: SKU to fill, date invalid
    entry("7", "90", sku="  ", date="21/03/2026"),  # SKU is only spaces
]


def test_valid_dates_are_converted_in_the_review_file(run):
    assert "2026-03-20" in list(entry_stock(run, MESSY, fill_sku=True)["review"]["date"])


def test_invalid_dates_are_left_alone(run):
    assert "nonsense" in list(entry_stock(run, MESSY, fill_sku=True)["review"]["date"])


def test_filled_sku_appears_in_the_output(run):
    result = entry_stock(run, MESSY, fill_sku=True)
    assert (result["review"]["sku"] == "A").all()
    assert (result["cleaned"]["sku"] == "A").all()


def test_no_cell_is_logged_twice(run):
    log = entry_stock(run, MESSY, fill_sku=True)["changes"]
    assert not log.duplicated(["source_row", "column"]).any()


def test_unchanged_values_are_not_logged(run):
    log = entry_stock(run, MESSY, fill_sku=True)["changes"]
    assert (log["old_value"] != log["new_value"]).all()


def test_every_logged_value_matches_the_output_file(run):
    result = entry_stock(run, MESSY, fill_sku=True)
    output = {}
    for name in ["cleaned", "review"]:
        output.update(result[name].set_index("_source_row").to_dict("index"))
    for change in result["changes"].itertuples():
        assert output[change.source_row][change.column] == change.new_value


# =====================================================================
# 30 RANDOM MESSY FILES, CHECKED AGAINST A SEPARATE CALCULATION
# =====================================================================

@pytest.mark.parametrize("seed", range(30))
def test_random_inventory_file(run, seed):
    rng = random.Random(seed)
    rows, units, value = [], 0, 0
    for _ in range(150):
        qty = rng.choice([str(rng.randint(1, 90)), str(rng.randint(1, 90)), "", "-6"])
        price = rng.choice([str(rng.randint(50, 2500)), str(rng.randint(50, 2500)), ""])
        date = rng.choice(["2026-03-15", "20/04/2026", "not recorded", ""])
        rows.append(entry(qty, price, sku=rng.choice("ABCD"), date=date))
        if qty and int(qty) >= 0:
            units += int(qty)
            if price:
                value += int(qty) * int(price)

    result = entry_stock(run, rows)
    assert len(result["cleaned"]) + len(result["review"]) + len(result["errors"]) == 150
    assert result["inventory"]["Quantity"].sum() == units
    assert result["inventory"]["Estimated stock value"].sum() == pytest.approx(value, abs=0.1)
    assert result["summary"]["Automatic Fixes"].iloc[0] == len(result["changes"])


# =====================================================================
# FIXED PROBLEMS, SO THEY NEVER COME BACK
# =====================================================================

def test_price_with_a_comma_when_column_was_left_as_text(run):
    row = first(entry_stock(run, [entry("10", "1,200")], price_type="text"))
    assert row["Estimated stock value"] == 12000


def test_same_sku_in_different_capitals_is_one_product(run):
    result = entry_stock(run, [entry(sku="SKU1"), entry(sku="sku1")])
    assert len(result["inventory"]) == 1


# ---- Inventory clean-up added for messy client files -------------------------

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
    assert got == {"0": "Accessories", "1": "Kitchen", "2": "Stationery", "3": "Kitchen",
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
    rows = [["1", "  accessory "]]
    result = clean(["item_id", "cat"], rows, columns)
    log = result["changes"]
    assert len(log) == 1
    assert log["old_value"].iloc[0] == "  accessory " and log["new_value"].iloc[0] == "Accessories"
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


if __name__ == "__main__":
    code = pytest.main([__file__, "-q"])
    if code == 0:
        print("All good.")
    raise SystemExit(code)


# ================================================================ orders / sales features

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


# ---- reference list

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


# ---- row rules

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
