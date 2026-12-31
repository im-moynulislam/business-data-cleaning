"""Last review before client work. Made-up data only."""

import json

import openpyxl
import pytest

import cleaner.api as cc
from cleaner.io.readers import read_table
from cleaner.profile import profile_table, read_for_profile, suggest_settings, write_profile
from helpers import write_csv

PEOPLE = {"name": {}, "email": {"type": "email", "case": "lower"}, "phone": {"phone": "bd"}, "company": {}}
HEADER = ["name", "email", "phone", "company"]
P = "01711111111"


def _merge(run, rows, *groups):
    groups = groups or ({"columns": ["name", "phone"], "action": "merge", "on_conflict": "keep"},)
    return run(HEADER, rows, {"columns": PEOPLE, "duplicate_groups": list(groups)})


def _all_in_review(result, count):
    assert len(result["errors"]) == 0 and len(result["cleaned"]) == 0 and len(result["review"]) == count
    assert all("different email" in why for why in result["review"]["_review_reason"])


# ---- bug 8: different emails never merge ----

def test_same_name_and_phone_with_different_emails_is_not_merged(run):
    _all_in_review(_merge(run, [["Smith", "j@acme.com", P, "Acme"], ["Smith", "m@acme.com", P, "Acme"]]), 2)


def test_empty_email_between_two_different_emails_merges_nobody(run):
    rows = [["Smith", "j@acme.com", P, "Acme"], ["Smith", "", P, "Acme"], ["Smith", "m@acme.com", P, "Acme"]]
    _all_in_review(_merge(run, rows), 3)


def test_chain_across_two_merge_rules_with_an_empty_email_in_the_middle(run):
    # A joins B by name + phone, B joins C by name + company
    rows = [["Ann Roe", "a@x.com", P, "Old"], ["Ann Roe", "", P, "Acme"], ["Ann Roe", "c@y.com", "01822222222", "Acme"]]
    _all_in_review(_merge(run, rows, {"columns": ["name", "phone"], "action": "merge", "on_conflict": "keep"},
                          {"columns": ["name", "company"], "action": "merge", "on_conflict": "keep"}), 3)


def test_chain_that_appears_only_after_a_value_was_filled_by_a_merge(run):
    # B has no company until it is merged with A; only then does A match C
    rows = [["Ann Roe", "", P, ""], ["Ann Roe", "a@x.com", P, "Acme"], ["Ann Roe", "c@y.com", "01822222222", "Acme"]]
    result = _merge(run, rows, {"columns": ["name", "phone"], "action": "merge", "survivor": "first"},
                    {"columns": ["name", "company"], "action": "merge"})
    _all_in_review(result, 3)


def test_emails_in_two_different_columns_are_different_emails(run):
    header = ["name", "email", "work_email", "phone"]
    result = run(header, [["Ann Roe", "a@x.com", "", P], ["Ann Roe", "", "b@y.com", P]],
                 {"columns": {"name": {}, "phone": {}},
                  "duplicate_groups": [{"columns": ["name", "phone"], "action": "merge", "on_conflict": "keep"}]})
    _all_in_review(result, 2)


def test_same_email_and_one_empty_email_still_merges(run):
    rows = [["Ann Roe", "a@x.com", P, "Acme"], ["Ann Roe", "A@X.com", P, ""], ["Ann Roe", "", P, ""]]
    result = _merge(run, rows)
    assert len(result["cleaned"]) == 1 and len(result["errors"]) == 2 and len(result["review"]) == 0


# ---- bug 9: a "do not call" counts for every row with that phone ----

def _calls(run, header, rows, columns=None, **extra):
    columns = columns if columns is not None else {"phone": {"phone": "bd"}}
    return run(header, rows, {"columns": columns, **extra})


def _reviewed(result):
    return {int(r): why for r, why in zip(result["review"]["_source_row"], result["review"]["_review_reason"])}


def test_other_row_with_the_same_phone_goes_to_review(run):
    result = _calls(run, ["name", "phone", "do_not_call"],
                    [["A", "+880 1711-111111", "Yes"], ["B", "01711111111", ""], ["C", "01822222222", ""]])
    assert set(_reviewed(result)) == {3}
    assert "do_not_call" in _reviewed(result)[3]
    assert list(result["review"]["do_not_call"]) == [""]  # the flag itself is not changed
    assert sorted(result["cleaned"]["name"]) == ["A", "C"]


def test_refusal_in_another_language_and_an_uncleaned_phone_column(run):
    result = _calls(run, ["name", "Mobile", "ne_pas_appeler"],
                    [["A", "01711-111111", "oui"], ["B", "+8801711111111", "non"]], columns={"name": {}})
    assert set(_reviewed(result)) == {3}


def test_refusal_follows_a_chain_of_phones(run):
    header = ["name", "phone", "work_phone", "do_not_call"]
    rows = [["A", P, "", "yes"], ["B", P, "01822222222", "no"], ["C", "", "01822222222", ""]]
    result = _calls(run, header, rows, columns={"name": {}})
    assert set(_reviewed(result)) == {3, 4}


def test_refusal_written_as_a_value_in_a_status_column(run):
    result = _calls(run, ["name", "phone", "status"], [["A", P, "Do not call"], ["B", P, "active"]])
    assert set(_reviewed(result)) == {3}


def test_email_only_unsubscribe_does_not_block_a_phone(run):
    result = _calls(run, ["name", "phone", "email_unsubscribed"], [["A", P, "yes"], ["B", P, ""]])
    assert len(result["review"]) == 0


def test_placeholder_numbers_do_not_link_people(run):
    result = _calls(run, ["name", "phone", "do_not_call"],
                    [["A", "0000000000", "yes"], ["B", "0000000000", ""]], columns={"name": {}})
    assert len(result["review"]) == 0


def test_an_unclear_value_does_not_carry_a_clear_refusal(run):
    result = _calls(run, ["name", "phone", "do_not_call"], [["A", P, "yes"], ["B", P, "maybe"], ["C", P, "yes"]])
    assert set(_reviewed(result)) == {3}


# ---- area B: values must not change silently ----

def _column(clean, values, kind):
    result = clean(["id", "v"], [[str(i), v] for i, v in enumerate(values)], {"v": {"type": kind, "invalid": "review"}})
    return list(result["cleaned"]["v"].astype(str)), result


def test_long_numbers_and_leading_zeros_survive_a_number_column(clean, tmp_path):
    for kind in ("whole_number", "number"):
        for values in (["19901234567890123", "19901234567890125"], ["007", "00120", "5"],
                       ["12345678901234567890", "1"], ["+8801711111111", "5"]):
            kept, result = _column(clean, values, kind)
            assert kept == values, (kind, values)
            written = next(result["folder"].glob("*_cleaned.csv")).read_text(encoding="utf-8-sig")
            assert all(f",{v}," in written for v in values), (kind, values, written)


def test_ordinary_numbers_are_still_numbers(clean):
    _, result = _column(clean, ["1", "25", "0"], "whole_number")
    assert str(result["cleaned"]["v"].dtype) == "Int64"
    _, result = _column(clean, ["1.5", "0.5"], "number")
    assert result["cleaned"]["v"].dtype == float


# ---- area B: settings suggested by --profile ----

def _suggested(tmp_path, header, rows):
    """Profile a made-up file, then clean it with the suggested settings unchanged."""
    path = write_csv(tmp_path / "in.csv", header, rows)
    df = read_for_profile([str(path)], None, {})
    folder = write_profile(df, path, tmp_path / "prof")
    settings = json.loads((folder / "suggested_settings.json").read_text(encoding="utf-8"))
    return cc.clean_file(path, settings, "t", tmp_path / "out"), settings, (folder / "profile.md").read_text(encoding="utf-8")


def _all_rows(result):
    return {int(r["_source_row"]): r for name in ("cleaned", "review") for r in result[name].to_dict("records")}


def test_profile_leaves_ambiguous_dates_alone_in_a_mixed_column(tmp_path):
    dates = ["25/04/2025", "04/26/2025", "03/04/2025", "2025-01-02"] * 3
    result, _, report = _suggested(tmp_path, ["ref", "order_date"], [[f"r{i}", d] for i, d in enumerate(dates)])
    rows = _all_rows(result)
    assert rows[4]["order_date"] == "03/04/2025" and 4 in set(result["review"]["_source_row"])
    assert rows[5]["order_date"] == "2025-01-02"
    assert "date_order" in report.split("## Please confirm")[1]


def test_profile_leaves_dates_alone_when_nothing_decides_the_order(tmp_path):
    dates = ["03/04/2025", "05/06/2025", "07/08/2025"] * 3
    result, _, _ = _suggested(tmp_path, ["ref", "order_date"], [[f"r{i}", d] for i, d in enumerate(dates)])
    assert list(result["review"]["order_date"]) == dates and len(result["cleaned"]) == 0


def test_profile_still_reads_dates_when_the_column_decides(tmp_path):
    result, settings, _ = _suggested(tmp_path, ["ref", "order_date"],
                                     [["a", "04/25/2025"], ["b", "03/04/2025"], ["c", "04/26/2025"]])
    assert list(result["cleaned"]["order_date"]) == ["2025-04-25", "2025-03-04", "2025-04-26"]
    assert settings["columns"]["order_date"]["date_order"] == "auto"


def test_hand_written_auto_order_flags_dates_it_could_not_decide(clean):
    result = clean(["id", "d"], [["1", "25/04/2025"], ["2", "04/26/2025"], ["3", "03/04/2025"]],
                   {"d": {"type": "date", "standardise": True, "date_order": "auto"}})
    assert ["either order" in f for f in result["cleaned"]["_flags"]] == [False, False, True]


def test_profile_null_words_never_blank_names_or_country_codes(tmp_path):
    rows = [["Na", "NA", "na@x.com"], ["Nil", "BD", "b@x.com"], ["Ann", "BD", "NA"], ["Bob", "BD", "c@x.com"],
            ["Cy", "BD", "d@x.com"]] * 2
    result, settings, _ = _suggested(tmp_path, ["last_name", "country", "email"], rows)
    got = _all_rows(result)
    assert got[2]["last_name"] == "Na" and got[3]["last_name"] == "Nil" and got[2]["country"] == "NA"
    assert got[4]["email"] == ""  # in an email column "NA" can only mean empty


def test_profile_sees_leading_zeros_anywhere_in_a_big_column(tmp_path):
    values = ["123456"] * 12000
    values[1] = "007891"  # not one of the sampled rows
    path = write_csv(tmp_path / "big.csv", ["member"], [[v] for v in values])
    settings = suggest_settings(profile_table(read_for_profile([str(path)], None, {})))
    assert settings["columns"]["member"].get("type") is None


@pytest.mark.parametrize("name", ["AT&T", "3M", "M&S", "7-ELEVEN", "H&M LTD"])
def test_company_tidying_does_not_break_short_names(clean, name):
    result = clean(["id", "company"], [["1", name]], {"company": {"company": True}})
    assert result["cleaned"]["company"].iloc[0] == name.replace("LTD", "Ltd")


# ---- area B: files that fail or are read wrongly ----

def _book(path, rows, merge=None, formats=()):
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    if merge:
        book.active.merge_cells(merge)
    for cell, code in formats:
        book.active[cell].number_format = code
    book.save(path)
    return path


def test_merged_title_row_above_the_header_in_excel(tmp_path):
    path = _book(tmp_path / "m.xlsx", [["Customer list 2025"], ["name", "city", "phone"], ["Ann", "Dhaka", "1"]], "A1:C1")
    table = read_table(path, None, {"header_row": "auto"})
    assert list(table.columns) == ["name", "city", "phone"] and table.values.tolist() == [["Ann", "Dhaka", "1"]]
    with pytest.raises(cc.CleanerError, match="header-row auto"):
        read_table(path)


def test_zeros_shown_by_an_excel_number_format_are_kept(tmp_path):
    path = _book(tmp_path / "z.xlsx", [["zip", "phone", "qty"], [501, 1711111111, 5], [2134.0, 1811111111, 7]],
                 formats=[("A2", "00000"), ("A3", "00000"), ("B2", "00000000000"), ("B3", "00000000000")])
    table = read_table(path)
    assert table.values.tolist() == [["00501", "01711111111", "5"], ["02134", "01811111111", "7"]]


def test_one_windows_line_does_not_garble_a_utf8_file(tmp_path):
    path = tmp_path / "mix.csv"
    path.write_bytes("name,city\nরহিম,ঢাকা\n".encode("utf-8") + b"Jos\xe9,Dhaka\n")
    table = read_table(path)
    assert table.values.tolist() == [["রহিম", "ঢাকা"], ["José", "Dhaka"]]
    assert any("line 3" in note for note in table.attrs["notes"])


def test_a_pure_windows_file_is_read_as_before(tmp_path):
    path = tmp_path / "w.csv"
    path.write_bytes("name,city\nJosé,Zürich\n".encode("cp1252"))
    table = read_table(path)
    assert table.values.tolist() == [["José", "Zürich"]]
    assert any("Read it as Windows-1252" in note for note in table.attrs["notes"])
