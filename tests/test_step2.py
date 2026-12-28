"""Notes, unknown settings, unicode, date order, similar duplicates, derived columns, merging, profiling."""

import json
import subprocess
import sys

import openpyxl
import pytest

import cleaner.api as cc
from cleaner.checks.fuzzy import normalise, similarity
from cleaner.io.merge import stack_tables
from cleaner.profile import profile_table, suggest_settings, write_profile
from cleaner.rules.dates import detect_date_order
from cleaner.rules.derive import date_part, find_place
from helpers import ROOT, write_csv


# ----------------------------------------------------------------- notes and typos

def test_no_notes_for_a_plain_file(clean):
    result = clean(["id", "v"], [["1", "x"]], {"v": {}})
    assert result["notes"] == [] and "Notes" not in result["summary"].columns


def test_notes_reach_the_summary_and_the_report(clean, tmp_path):
    path = tmp_path / "semi.csv"
    path.write_text("id;v\n1;x\n", encoding="utf-8")
    result = cc.clean_file(path, {"columns": {"v": {}}}, "t", tmp_path / "out")
    assert "semicolon" in result["summary"]["Notes"].iloc[0] and result["notes"]


def test_unknown_setting_names_are_reported_with_a_hint(clean):
    result = clean(["id", "v"], [["1", "x"]], {"v": {"mising": "review"}}, duplicate_group=[])
    text = " ".join(result["notes"])
    assert 'unknown setting "mising"' in text and 'Did you mean "missing"' in text
    assert 'unknown setting "duplicate_group"' in text and 'Did you mean "duplicate_groups"' in text


def test_names_starting_with_underscore_are_comments(clean):
    result = clean(["id", "v"], [["1", "x"]], {"v": {"_note": "free text"}}, _comment="hello")
    assert result["notes"] == []


def test_built_in_types_and_samples_have_no_warnings():
    for settings in cc.BUILT_IN.values():
        assert cc.settings_warnings(settings) == []
    for path in (ROOT / "samples").rglob("settings.json"):
        assert cc.settings_warnings(json.loads(path.read_text(encoding="utf-8"))) == [], path


@pytest.mark.parametrize("read", [
    {"header_row": 0}, {"header_row": "first"}, {"header_rows": 9}, {"delimiter": "colon"}, {"fix_mojibake": "yes"},
    {"encoding": 5}, "auto"])
def test_bad_read_settings_stop(read):
    with pytest.raises(cc.CleanerError):
        cc.check_settings({"columns": {"a": {}}, "read": read})


def test_read_settings_from_the_settings_file(tmp_path):
    book = openpyxl.Workbook()
    ws = book.active
    ws.append(["Report"])
    ws.append(["name", "qty"])
    ws.append(["a", 1])
    ws.append(["Total", 1])
    book.save(tmp_path / "a.xlsx")
    settings = {"columns": {"name": {}, "qty": {"type": "number"}}, "read": {"header_row": "auto", "drop_total_rows": True}}
    result = cc.clean_file(tmp_path / "a.xlsx", settings, "t", tmp_path / "out")
    assert result["cleaned"]["name"].tolist() == ["a"]
    assert any("Total" in n for n in result["notes"])


def test_excel_report_can_be_switched_off(clean):
    result = clean(["id", "v"], [["1", "x"]], {"v": {}}, excel_report=False)
    assert not list(result["folder"].glob("*.xlsx")) and list(result["folder"].glob("*.csv"))
    with pytest.raises(cc.CleanerError):
        cc.check_settings({"columns": {"a": {}}, "excel_report": "no"})


# -------------------------------------------------------------------------- unicode

def test_unicode_cleanup_is_opt_in(run):
    value = "Rahim\u00a0Uddin\u200b \u2019s \uff11\uff12"
    off = run(["id", "n"], [["1", value]], {"columns": {"n": {}}})
    on = run(["id", "n"], [["1", value]], {"columns": {"n": {}}, "unicode_cleanup": True})
    assert off["cleaned"]["n"].iloc[0] != on["cleaned"]["n"].iloc[0]
    assert on["cleaned"]["n"].iloc[0] == "Rahim Uddin 's 12"
    assert "hidden" in on["changes"]["action"].iloc[0]


def test_unicode_cleanup_keeps_bangla_joiners(run):
    word = "র\u200dে\u200cক"
    result = run(["id", "n"], [["1", word]], {"columns": {"n": {}}, "unicode_cleanup": True})
    assert result["cleaned"]["n"].iloc[0] == word


# ------------------------------------------------------------------------ date order

def test_detect_date_order():
    assert detect_date_order(["25/03/2025", "01/02/2025"])[0] == "dmy"
    assert detect_date_order(["03/25/2025", "01/02/2025"])[0] == "mdy"
    assert detect_date_order(["03/25/2025", "26/02/2025"])[0] == "mixed"
    assert detect_date_order(["01/02/2025"]) == ("dmy", 1, (0, 0))


DATE = {"date": {"type": "date", "standardise": True, "invalid": "review"}}


def run_dates(clean, values, order):
    columns = {"date": {**DATE["date"], **({"date_order": order} if order else {})}}
    return clean(["id", "date"], [[str(i), v] for i, v in enumerate(values)], columns)


def test_date_order_mdy_and_dmy(clean):
    assert run_dates(clean, ["03/25/2025"], None)["review"]["date"].iloc[0] == "03/25/2025"  # old behaviour
    assert run_dates(clean, ["03/25/2025", "01/02/2025"], "mdy")["cleaned"]["date"].tolist() == ["2025-03-25", "2025-01-02"]
    assert run_dates(clean, ["25/03/2025", "01/02/2025"], "dmy")["cleaned"]["date"].tolist() == ["2025-03-25", "2025-02-01"]


def test_date_order_auto_decides_from_the_column(clean):
    result = run_dates(clean, ["03/25/2025", "01/02/2025", "2025-04-05"], "auto")
    assert result["cleaned"]["date"].tolist() == ["2025-03-25", "2025-01-02", "2025-04-05"]
    assert any("month first" in n for n in result["notes"])


def test_date_order_auto_says_when_it_cannot_know(clean):
    result = run_dates(clean, ["03/04/2025", "01/02/2025"], "auto")
    assert result["cleaned"]["date"].tolist() == ["2025-04-03", "2025-02-01"]
    assert any("could be day-first or month-first" in n for n in result["notes"])


def test_date_order_auto_with_mixed_columns(clean):
    result = run_dates(clean, ["03/25/2025", "26/02/2025", "01/02/2025"], "auto")
    assert result["cleaned"]["date"].tolist() == ["2025-03-25", "2025-02-26", "2025-02-01"]
    assert any("both day-first" in n for n in result["notes"])


def test_date_order_newer_formats(clean):
    result = run_dates(clean, ["20250102", "02-Jan-25", "02/01/25"], "dmy")
    assert result["cleaned"]["date"].tolist() == ["2025-01-02"] * 3


def test_date_order_needs_a_date_column():
    with pytest.raises(cc.CleanerError):
        cc.check_settings({"columns": {"a": {"date_order": "dmy"}}})


# ------------------------------------------------------------------- similar duplicates

def test_normalise_and_similarity():
    assert normalise("Md. Rahim  Uddin") == normalise("Uddin Rahim")
    assert normalise("Nova Tech Ltd.") == normalise("NOVA TECH LIMITED")
    assert normalise("Sheikh Rahim") != normalise("Rahim")  # Sheikh is also a surname
    assert similarity("rahim uddin", "rahim uddinn") > 0.9
    assert similarity("rahim uddin", "karim sheikh") < 0.5


GROUP = {"columns": ["name"], "similar": 0.85, "action": "review"}
PEOPLE = [["1", "Rahim Uddin", "01711111111", "a@x.com", "Dhaka"],
          ["2", "Md. Rahim Uddinn", "01711111111", "b@x.com", "Dhaka"],
          ["3", "Rahim Uddin", "01822222222", "c@x.com", "Sylhet"],
          ["4", "Karim Ali", "01933333333", "d@x.com", "Dhaka"]]
HEAD = ["id", "name", "phone", "email", "city"]


def similar_run(clean, group, rows=PEOPLE):
    return clean(HEAD, rows, {"name": {}, "phone": {"phone": True}, "email": {}, "city": {}}, duplicate_groups=[group])


def test_similar_names_alone_find_every_pair(clean):
    result = similar_run(clean, GROUP)
    assert sorted(result["review"]["_source_row"]) == [2, 3, 4]  # rows 1, 2 and 3 (file rows 2-4) look alike
    assert "similar name" in result["review"]["_review_reason"].iloc[0]


def test_same_any_needs_a_shared_phone_or_email(clean):
    result = similar_run(clean, {**GROUP, "same_any": ["phone", "email"]})
    assert sorted(result["review"]["_source_row"]) == [2, 3]


def test_same_needs_the_same_value(clean):
    result = similar_run(clean, {**GROUP, "same": ["city"]})
    assert sorted(result["review"]["_source_row"]) == [2, 3]
    assert "same city" in result["review"]["_review_reason"].iloc[0]


def test_similar_flag_marks_only_the_later_rows(clean):
    result = similar_run(clean, {**GROUP, "same_any": ["phone"], "action": "flag"})
    assert result["cleaned"]["_flags"].tolist() == ["", "Possible duplicate (similar name, same phone), first seen on row 2", "", ""]


def test_similar_ignore_words(clean):
    rows = [["1", "Alpha Traders", "1", "a", "x"], ["2", "Alpha Enterprise", "1", "a", "x"]]
    plain = similar_run(clean, {**GROUP, "similar": 0.9}, rows)
    assert len(plain["review"]) == 0
    words = similar_run(clean, {**GROUP, "similar": 0.9, "ignore_words": ["traders", "enterprise"]}, rows)
    assert len(words["review"]) == 2


@pytest.mark.parametrize("group", [
    {"columns": ["name"], "similar": 0.2}, {"columns": ["name"], "similar": "high"},
    {"columns": ["name"], "same": ["city"]}, {"columns": ["name"], "similar": 0.9, "same": "city"},
    {"columns": ["name"], "similar": 0.9, "same_any": ["nope"]}])
def test_bad_similar_settings_stop(group):
    with pytest.raises(cc.CleanerError):
        cc.check_settings({"columns": {"name": {}, "city": {}}, "duplicate_groups": [group]})


def test_a_huge_block_is_skipped_not_slow():
    import pandas as pd
    from cleaner.checks.fuzzy import similar_groups
    df = pd.DataFrame({"n": ["same name"] * 450}, index=range(2, 452))
    clusters, skipped = similar_groups(df, ["n"], [], 0.9, lambda s: s)
    assert skipped > 0 and clusters == []


# -------------------------------------------------------------------- derived columns

def test_find_place():
    assert find_place("House 5, Dhaka Road, Cumilla") == ("Cumilla", "Chattogram")
    assert find_place("Agrabad, Chittagong") == ("Chattogram", "Chattogram")
    assert find_place("মিরপুর, ঢাকা") == ("Dhaka", "Dhaka")
    assert find_place("Cox's Bazar sea beach") == ("Cox's Bazar", "Chattogram")
    assert find_place("Nowhere 12") == ("", "")
    assert find_place("Bogra Sadar") == ("Bogura", "Rajshahi")
    assert find_place("Dhakaia")[0] == ""  # a word that only starts with a place name


def test_date_parts():
    assert date_part("2025-03-14", "weekday") == "Friday"
    assert date_part("2025-03-14", "quarter") == "Q1"
    assert date_part("2025-03-14", "month_name") == "March"
    assert date_part("not a date", "year") == ""


def test_derive_rules(run):
    settings = {"columns": {"name": {"case": "title"}, "phone": {}, "note": {}, "address": {},
                            "d": {"type": "date", "standardise": True},
                            "first": {"case": "upper"}, "last": {}, "code": {}, "label": {}, "district": {}, "division": {},
                            "d_year": {}, "d_weekday": {}},
                "derive": [
                    {"type": "split", "column": "first", "from": "name", "part": 1},
                    {"type": "split", "column": "last", "from": "name", "part": -1},
                    {"type": "extract", "column": "code", "from": "note", "pattern": r"ref[: ]+(\d+)", "group": 1},
                    {"type": "concat", "column": "label", "from": ["name", "phone"], "separator": " / "},
                    {"type": "bd_location", "from": "address"},
                    {"type": "date_parts", "from": "d", "parts": ["year", "weekday"]}]}
    result = run(["id", "name", "phone", "note", "address", "d"],
                 [["1", "rahim ali uddin", "017", "see ref: 4412 please", "Mirpur, Dhaka", "2025-03-14"]], settings)
    row = result["cleaned"].iloc[0]
    assert (row["first"], row["last"], row["code"], row["label"]) == ("RAHIM", "Uddin", "4412", "Rahim Ali Uddin / 017")
    assert (row["district"], row["division"], row["d_year"], row["d_weekday"]) == ("Dhaka", "Dhaka", "2025", "Friday")


def test_derived_columns_can_be_validated(run):
    settings = {"columns": {"address": {}, "district": {"missing": "review"}},
                "derive": [{"type": "bd_location", "from": "address"}]}
    result = run(["id", "address"], [["1", "Mirpur, Dhaka"], ["2", "Unknown place"]], settings)
    assert result["review"]["_review_reason"].tolist() == ["Missing district"]


def test_derive_skips_rules_whose_column_is_not_in_the_file(run):
    settings = {"columns": {"name": {}, "address": {"required_column": False}, "district": {}},
                "derive": [{"type": "bd_location", "from": "address"}]}
    result = run(["id", "name"], [["1", "a"]], settings)
    assert "district" not in result["cleaned"].columns and any("not in the file" in n for n in result["notes"])


def test_derive_does_not_change_other_outputs(run):
    base = {"columns": {"name": {}, "address": {}}}
    plain = run(["id", "name", "address"], [["1", "a", "Dhaka"]], base)
    derived = run(["id", "name", "address"], [["1", "a", "Dhaka"]], {**base, "derive": [{"type": "bd_location", "from": "address"}]})
    assert [c for c in derived["cleaned"].columns if c not in plain["cleaned"].columns] == ["district", "division"]


@pytest.mark.parametrize("rules", [
    "split", [{"type": "nope"}], [{"type": "split", "from": "a"}], [{"type": "split", "column": "x", "from": "zz"}],
    [{"type": "extract", "column": "x", "from": "a", "pattern": "("}], [{"type": "extract", "column": "x", "from": "a"}],
    [{"type": "concat", "column": "x", "from": "a"}], [{"type": "date_parts", "from": "a", "parts": ["hour"]}],
    [{"type": "split", "column": "x", "from": "a", "colour": "red"}], [{"type": "split", "column": "x", "from": "a", "part": "1"}]])
def test_bad_derive_rules_stop(rules):
    with pytest.raises(cc.CleanerError):
        cc.check_settings({"columns": {"a": {}}, "derive": rules})


# ------------------------------------------------------------------------- merging

def test_stack_tables_matches_columns_by_name(tmp_path):
    one = write_csv(tmp_path / "jan.csv", ["Name", "Qty"], [["a", "1"], ["b", "2"]])
    two = write_csv(tmp_path / "feb.csv", ["qty", "name", "extra"], [["3", "c", "x"]])
    table = cc.read_and_stack([one, two])
    assert table["Name"].tolist() == ["a", "b", "c"] and table["Qty"].tolist() == ["1", "2", "3"]
    assert table["extra"].tolist() == ["", "", "x"]
    assert table["_source_file"].tolist() == ["jan.csv", "jan.csv", "feb.csv"]
    assert table["_file_row"].tolist() == ["2", "3", "2"]
    assert len(set(table.index)) == 3
    assert any("no column" in n for n in table.attrs["notes"])


def test_stack_nothing_and_one_file(tmp_path):
    with pytest.raises(cc.CleanerError):
        stack_tables([])
    one = write_csv(tmp_path / "a.csv", ["x"], [["1"]])
    assert "_source_file" not in cc.read_and_stack([one]).columns


def test_a_bad_file_in_a_stack_is_named(tmp_path):
    good = write_csv(tmp_path / "a.csv", ["x"], [["1"]])
    (tmp_path / "bad.csv").write_text("")
    with pytest.raises(cc.CleanerError, match="bad.csv"):
        cc.read_and_stack([good, tmp_path / "bad.csv"])


# ------------------------------------------------------------------------ profiling

def test_profile_finds_the_kinds_of_columns():
    import pandas as pd
    rows = 60
    df = pd.DataFrame({
        "customer_id": [f"C{10000 + i}" for i in range(rows)],
        "name": [f"Person {i}" if i % 3 else f" PERSON {i} " for i in range(rows)],
        "email": [f"p{i}@x.com" if i % 10 else "n/a" for i in range(rows)],
        "phone": [f"017{i:08d}" for i in range(rows)],
        "when": [f"{(i % 28) + 1:02d}/{(i % 12) + 1:02d}/2025" for i in range(rows)],
        "amount": [f"{1000 + i},50" if i % 7 == 0 else str(1000 + i) for i in range(rows)],
        "status": ["Open", "open", "Closed"] * 20,
        "empty": [""] * rows}, index=range(2, rows + 2)).astype(object)
    profile = profile_table(df)
    kinds = {c["column"]: c["kind"] for c in profile["columns"]}
    assert kinds["customer_id"] == "id" and kinds["email"] == "email" and kinds["phone"] == "phone (Bangladesh)"
    assert kinds["when"] == "date" and kinds["status"] == "category" and kinds["empty"] == "empty"
    spec = suggest_settings(profile)
    cc.check_settings(spec)
    assert spec["columns"]["customer_id"]["id_format"] == {"prefix": "C", "digits": 5}
    assert spec["columns"]["when"]["date_order"] == "auto" and spec["columns"]["empty"] == {"required_column": False}
    assert "null_words" not in spec  # "n/a" is already a default null word
    assert spec["duplicate_groups"][0]["same_any"] == ["email", "phone"]
    problems = " ".join(i for c in profile["columns"] for i in c["issues"])
    assert "spaces at the start or end" in problems and "capital letters" in problems.lower()


@pytest.mark.parametrize("name", ["customers", "inventory", "sales", "contacts", "leads"])
def test_suggested_settings_run_on_every_sample(name, tmp_path, monkeypatch):
    folder = ROOT / "samples" / "projects" / name
    monkeypatch.chdir(folder)
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    table = cc.read_table("input.csv", options=settings.get("read"))
    suggested = suggest_settings(profile_table(table))
    cc.check_settings(suggested)
    result = cc.clean_file("input.csv", suggested, name, tmp_path, df=table)
    assert len(result["cleaned"]) + len(result["review"]) + len(result["errors"]) == len(table)
    assert cc.settings_warnings(suggested) == []


def test_write_profile_makes_three_files(tmp_path):
    table = cc.read_table(ROOT / "samples" / "projects" / "customers" / "input.csv")
    folder = write_profile(table, "customers.csv", tmp_path)
    assert sorted(p.name for p in folder.iterdir()) == ["profile.md", "profile.xlsx", "suggested_settings.json"]
    cc.check_settings(json.loads((folder / "suggested_settings.json").read_text(encoding="utf-8")))
    assert "# Data profile" in (folder / "profile.md").read_text(encoding="utf-8")
    assert openpyxl.load_workbook(folder / "profile.xlsx").sheetnames == ["Columns", "Problems", "Suggested settings"]


def test_profile_notes_header_and_encoding_advice(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("Report;;\nname;city\nRahim;Dhaka\nKarim;Sylhet\n", encoding="utf-8")
    table = cc.read_table(path, options={"header_row": "auto"})
    assert suggest_settings(profile_table(table))["read"] == {"header_row": "auto"}


# ---------------------------------------------------------------------------- the command line

def run_cli(*args, cwd):
    return subprocess.run([sys.executable, str(ROOT / "clean_csv.py"), *map(str, args)], capture_output=True, text=True, cwd=cwd)


def test_cli_profile(tmp_path):
    result = run_cli(ROOT / "samples" / "projects" / "customers" / "input.csv", tmp_path / "out", "--profile", cwd=tmp_path)
    assert result.returncode == 0 and "Profile report" in result.stdout
    assert list((tmp_path / "out").rglob("suggested_settings.json"))


def test_cli_stacks_files_and_reads_title_lines(tmp_path):
    first = tmp_path / "jan.csv"
    first.write_text("Sales Jan\ncustomer_id,name,email,phone,city,order_amount,signup_date\n"
                     "C1,rahim,r@x.com,01711111111,dhaka,10,2025-01-02\n", encoding="utf-8")
    second = write_csv(tmp_path / "feb.csv", ["customer_id", "name", "email", "phone", "city", "order_amount", "signup_date"],
                       [["C2", "karim", "k@x.com", "01722222222", "sylhet", "20", "2025-02-03"]])
    client = tmp_path / "clients"
    client.mkdir()
    (client / "t.json").write_text(json.dumps({"columns": {"customer_id": {}, "name": {"case": "title"}}}), encoding="utf-8")
    result = run_cli(first, tmp_path / "out", "--also", second, "--header-row", "auto", "--type", "customers", cwd=tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Note: 2 files were stacked" in result.stdout and "Skipped 1 line" in result.stdout
    cleaned = next((tmp_path / "out").rglob("*_cleaned.csv")).read_text(encoding="utf-8-sig")
    assert "_source_file" in cleaned and "jan.csv" in cleaned and "feb.csv" in cleaned


def test_cli_delimiter_and_encoding_options(tmp_path):
    path = tmp_path / "a.txt"
    path.write_bytes("customer_id:name:email\nC1:José:a@x.com\n".encode("cp1252"))
    result = run_cli(path, tmp_path / "out", "--type", "customers", "--delimiter", ":", "--encoding", "cp1252", cwd=tmp_path)
    assert result.returncode == 0, result.stdout
    assert "José" in next((tmp_path / "out").rglob("*_cleaned.csv")).read_text(encoding="utf-8-sig") or \
        "José" in next((tmp_path / "out").rglob("*_review.csv")).read_text(encoding="utf-8-sig")
