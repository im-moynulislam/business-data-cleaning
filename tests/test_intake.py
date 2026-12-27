"""Files as they arrive in real life: odd encodings, separators, title rows, merged cells, JSON, databases."""

import json
import sqlite3

import openpyxl
import pytest

import cleaner.api as cc


def test_semicolon_and_tab_and_pipe(tmp_path):
    for delimiter, name in ((";", "a.csv"), ("\t", "a.tsv"), ("|", "a.txt")):
        path = tmp_path / name
        path.write_text(f"name{delimiter}city\nRahim{delimiter}Dhaka\nKarim{delimiter}Sylhet\n", encoding="utf-8")
        table = cc.read_table(path)
        assert list(table.columns) == ["name", "city"] and len(table) == 2
        assert table.attrs["notes"]


def test_comma_files_are_untouched_by_sniffing(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text('name,note\nRahim,"a;b;c"\n', encoding="utf-8")
    table = cc.read_table(path)
    assert list(table.columns) == ["name", "note"] and table["note"].iloc[0] == "a;b;c"
    assert table.attrs["notes"] == []


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le"])
def test_utf16(tmp_path, encoding):
    path = tmp_path / "a.csv"
    path.write_bytes("name,city\nরহিম,ঢাকা\n".encode(encoding))
    table = cc.read_table(path)
    assert table["city"].iloc[0] == "ঢাকা"


def test_latin1_fallback_never_crashes(tmp_path):
    path = tmp_path / "a.csv"
    path.write_bytes(b"name\n\x81\x8d caf\xe9\n")
    assert len(cc.read_table(path)) == 1


def test_mojibake_is_noticed_and_can_be_repaired(tmp_path):
    path = tmp_path / "a.csv"
    good = "name,city\nJosé,ঢাকা\n"
    broken = good.encode("utf-8").decode("latin-1")
    path.write_text(broken, encoding="utf-8")
    assert any("garbled" in n for n in cc.read_table(path).attrs["notes"])
    fixed = cc.read_table(path, options={"fix_mojibake": True})
    assert fixed["name"].iloc[0] == "José" and fixed["city"].iloc[0] == "ঢাকা"


def title_excel(path, merged=False):
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = "Report"
    ws.append(["Monthly sales report"])
    ws.append(["Prepared by accounts"])
    ws.append([])
    ws.append(["name", "city", "amount"])
    ws.append(["Rahim", "Dhaka", 100])
    ws.append(["Karim", "Sylhet", 250])
    if merged:
        ws.append(["Karim", None, 5])
        ws.merge_cells("B6:B7")
    ws.append(["Total", None, 350])
    book.save(path)
    return path


def test_title_rows_and_totals(tmp_path):
    path = title_excel(tmp_path / "a.xlsx")
    with pytest.raises(cc.CleanerError, match="header-row auto"):
        cc.read_table(path)  # default: the first line is the header
    table = cc.read_table(path, options={"header_row": "auto", "drop_total_rows": True})
    assert list(table.columns) == ["name", "city", "amount"]
    assert table["name"].tolist() == ["Rahim", "Karim"]
    assert list(table.index) == [5, 6]
    assert any("Skipped 2" in n for n in table.attrs["notes"])


def test_merged_cells_are_filled(tmp_path):
    table = cc.read_table(title_excel(tmp_path / "a.xlsx", merged=True),
                          options={"header_row": 4, "drop_total_rows": True})
    assert table["city"].tolist() == ["Dhaka", "Sylhet", "Sylhet"]


def test_two_header_lines(tmp_path):
    book = openpyxl.Workbook()
    ws = book.active
    ws.append(["Sales", None, "Cost", None])
    ws.append(["Jan", "Feb", "Jan", "Feb"])
    ws.append([1, 2, 3, 4])
    ws.merge_cells("A1:B1")
    ws.merge_cells("C1:D1")
    book.save(tmp_path / "a.xlsx")
    table = cc.read_table(tmp_path / "a.xlsx", options={"header_rows": 2})
    assert list(table.columns) == ["Sales Jan", "Sales Feb", "Cost Jan", "Cost Feb"]


def test_all_sheets_are_stacked(tmp_path):
    book = openpyxl.Workbook()
    book.active.title = "Jan"
    book["Jan"].append(["name", "qty"])
    book["Jan"].append(["a", 1])
    feb = book.create_sheet("Feb")
    feb.append(["name", "qty", "extra"])
    feb.append(["b", 2, "x"])
    book.create_sheet("Empty").append(["name"])
    book.save(tmp_path / "a.xlsx")
    table = cc.read_table(tmp_path / "a.xlsx", "all")
    assert table["name"].tolist() == ["a", "b"] and table["_sheet"].tolist() == ["Jan", "Feb"]
    assert table["extra"].tolist() == ["", "x"] and table["_sheet_row"].tolist() == [2, 2]
    assert len(set(table.index)) == 2


def test_json_and_jsonl(tmp_path):
    data = [{"name": "Rahim", "address": {"city": "Dhaka"}, "tags": ["a"], "age": 30.0, "ok": True},
            {"name": "Karim", "age": None, "extra": 1}]
    (tmp_path / "a.json").write_text(json.dumps(data), encoding="utf-8")
    (tmp_path / "b.jsonl").write_text("\n".join(json.dumps(d) for d in data), encoding="utf-8")
    (tmp_path / "c.json").write_text(json.dumps({"data": data}), encoding="utf-8")
    for name in ("a.json", "b.jsonl", "c.json"):
        table = cc.read_table(tmp_path / name)
        assert table.columns.tolist() == ["name", "address.city", "tags", "age", "ok", "extra"]
        assert table.iloc[0].tolist() == ["Rahim", "Dhaka", '["a"]', "30", "true", ""]
        assert list(table.index) == [2, 3]


def test_bad_json(tmp_path):
    (tmp_path / "a.json").write_text('{"a": 1}', encoding="utf-8")
    with pytest.raises(cc.CleanerError):
        cc.read_table(tmp_path / "a.json")


def test_sqlite(tmp_path):
    con = sqlite3.connect(tmp_path / "a.db")
    con.execute("create table customers (name text, spend real)")
    con.execute("insert into customers values ('Rahim', 10.0), ('Karim', null)")
    con.commit()
    table = cc.read_table(tmp_path / "a.db")
    assert table.values.tolist() == [["Rahim", "10"], ["Karim", ""]]
    con.execute("create table other (x)")
    con.commit()
    con.close()
    with pytest.raises(cc.CleanerError):
        cc.read_table(tmp_path / "a.db")
    assert len(cc.read_table(tmp_path / "a.db", "customers")) == 2
    with pytest.raises(cc.CleanerError):
        cc.read_table(tmp_path / "a.db", "nope")


def test_pdf_and_old_formats_give_a_clear_message(tmp_path):
    for name in ("a.pdf", "a.xlsb", "a.ods"):
        (tmp_path / name).write_bytes(b"x")
        with pytest.raises(cc.CleanerError):
            cc.read_table(tmp_path / name)


def test_formulas_without_results_are_noticed(tmp_path):
    book = openpyxl.Workbook()
    ws = book.active
    ws.append(["a", "b"])
    ws.append([1, "=A2*2"])
    book.save(tmp_path / "a.xlsx")
    table = cc.read_table(tmp_path / "a.xlsx")
    assert table["b"].iloc[0] == "" and any("formula" in n for n in table.attrs["notes"])
