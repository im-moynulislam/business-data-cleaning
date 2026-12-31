"""Last review before real client work. All data is made up."""

import importlib.util
import json
import subprocess

import pytest

import cleaner.api as cc
from cleaner import advisor, crm_job
from cleaner.check_run import check_run
from cleaner.client_report import build_client_report
from cleaner.crm_delivery import PATTERNS
from cleaner.errors import CleanerError
from cleaner.jobs import add_files, new_job
from helpers import ROOT, write_csv

# ---- derive must never replace a value the client sent ----

OVERWRITES = [
    (["name", "first_name"], ["Rahim Uddin", "Md. Abdur"],
     {"type": "split", "from": "name", "column": "first_name", "part": 1}),
    (["address", "district"], ["House 1 Dhaka", "Sylhet"], {"type": "bd_location", "from": "address"}),
    (["name", "Full Name"], ["Jo Lee", "Dr Joanne Lee-Smith"],
     {"type": "concat", "from": ["name"], "column": "full_name"}),
    (["address"], ["House 1 Dhaka"], {"type": "extract", "from": "address", "column": "address", "pattern": r"\d+"}),
]


@pytest.mark.parametrize("header,row,rule", OVERWRITES)
def test_derive_never_replaces_a_value_from_the_file(tmp_path, header, row, rule):
    path = write_csv(tmp_path / "in.csv", header, [row])
    columns = {"name": {"required_column": False}, "address": {"required_column": False},
               "full_name": {"required_column": False}}
    with pytest.raises(CleanerError, match="derive"):
        cc.clean_file(path, {"columns": columns, "derive": [rule]}, "t", tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_derive_still_fills_an_empty_column(run):
    result = run(["name", "first_name"], [["Rahim Uddin", ""]],
                 {"columns": {"name": {}}, "derive": [{"type": "split", "from": "name", "column": "first_name"}]})
    assert list(result["cleaned"]["first_name"]) == ["Rahim"]


# ---- a number column writes the text it was given ----

def _written(result):
    path = next(result["folder"].glob("*_cleaned.csv"))
    return [line.split(",")[1:-1] for line in path.read_text(encoding="utf-8-sig").splitlines()[1:]]


@pytest.mark.parametrize("kind,values", [
    ("number", ["123456789012345", "", "100000000000001"]),   # long ID beside an empty cell
    ("number", ["123456789012345", "2.5"]),
    ("number", ["1.5", "0.0000001"]),
    ("number", ["4.42E+11", "1e3"]),
    ("whole_number", ["1e3", "5", ""]),
    ("number", ["4140", "", "619"]),                          # an empty cell must not add ".0"
])
def test_number_columns_do_not_rewrite_values_without_logging(tmp_path, kind, values):
    path = write_csv(tmp_path / "in.csv", ["id", "v"], [[str(i), v] for i, v in enumerate(values)])
    settings = {"columns": {"v": {"type": kind}}}
    result = cc.clean_file(path, settings, "t", tmp_path / "out")
    assert [row[1] for row in _written(result)] == values
    assert check_run(path, settings, result["folder"]) == []


# ---- delivery ----

def _crm_job(tmp_path, client="Acme", settings_name="acme"):
    (tmp_path / "clients").mkdir(exist_ok=True)
    (tmp_path / "clients" / f"{settings_name}.json").write_text(
        json.dumps({"columns": {"first_name": {}, "last_name": {}, "email": {"type": "email"}}}), encoding="utf-8")
    job = new_job(client, tmp_path / "jobs")
    add_files(job, [write_csv(tmp_path / "old.csv", ["first_name", "last_name", "email"],
                              [["Old", "Person", "old@x.com"]])])
    return job


def _delivered(job):
    return [p.name for p in (job / "deliver").iterdir()]


RUN = ["--client", "acme", "--target", "hubspot"]


def test_approve_refuses_after_a_new_file_was_added_without_a_new_run(tmp_path):
    job = _crm_job(tmp_path)
    assert crm_job.main([str(job), *RUN]) == 0
    add_files(job, [write_csv(tmp_path / "new.csv", ["first_name", "last_name", "email"],
                              [["New", "Person", "new@x.com"]])])
    assert crm_job.main([str(job), "--approve"]) == 1
    assert _delivered(job) == []


@pytest.mark.parametrize("again", [
    [*RUN, "--file", "nope.csv"],                 # fails at input selection
    [*RUN, "--country", "Canada"],                # refused before any step
])
def test_a_new_run_leaves_nothing_of_an_earlier_delivery(tmp_path, again):
    job = _crm_job(tmp_path)
    assert crm_job.main([str(job), *RUN]) == 0
    assert crm_job.main([str(job), "--approve"]) == 0
    assert crm_job.main([str(job), *again]) == 1
    assert _delivered(job) == []
    assert crm_job.main([str(job), "--approve"]) == 1
    assert _delivered(job) == []


def test_a_refused_approve_leaves_deliver_empty(tmp_path):
    job = _crm_job(tmp_path)
    assert crm_job.main([str(job), *RUN]) == 0
    assert crm_job.main([str(job), "--approve"]) == 0
    next(job.glob("output/*/*/*_cleaned.csv")).write_text("changed", encoding="utf-8")
    assert crm_job.main([str(job), "--approve"]) == 1
    assert _delivered(job) == []


def test_another_settings_name_never_reaches_the_client(tmp_path, capsys):
    job = _crm_job(tmp_path, client="Acme", settings_name="othercorp")
    assert crm_job.main([str(job), "--client", "othercorp", "--target", "hubspot"]) == 0
    assert "WARNING" in capsys.readouterr().out
    assert crm_job.main([str(job), "--approve"]) == 0
    assert "WARNING" in capsys.readouterr().out
    for path in (job / "deliver").iterdir():
        assert "othercorp" not in path.name
        assert "othercorp" not in path.read_text(encoding="utf-8-sig").casefold()


# ---- no client values on screen or in the client report ----

HEADERLESS = ("Zerina,Qadir,zerina.qadir@secret.example,01711999888\n"
              "Bo,Li,bo@secret.example,01711999777\n")


def test_advisor_prints_no_values_of_a_file_without_a_header_row(tmp_path, capsys):
    path = tmp_path / "nohead.csv"
    path.write_text(HEADERLESS, encoding="utf-8")
    assert advisor.main(["file", str(path)]) == 0
    out = capsys.readouterr().out
    assert "secret" not in out and "01711999888" not in out and "Zerina" not in out


def test_client_report_shows_no_values_of_a_file_without_a_header_row(tmp_path):
    path = tmp_path / "nohead.csv"
    path.write_text("zerina@secret.example,01711 999888\n  a@b.com ,  5 \n", encoding="utf-8")
    result = cc.clean_file(path, {"columns": {"x": {"required_column": False}}}, "l", tmp_path / "out")
    text = build_client_report(result["folder"]).read_text(encoding="utf-8")
    assert "secret" not in text and "999888" not in text


def test_a_repeated_reference_line_is_reported_without_its_value(tmp_path):
    ref = write_csv(tmp_path / "ref.csv", ["code", "price"], [["SECRETCODE", "1"], ["SECRETCODE", "2"]])
    path = write_csv(tmp_path / "in.csv", ["code", "price"], [["SECRETCODE", "1"]])
    settings = {"columns": {"code": {}, "price": {}},
                "reference": {"file": str(ref), "key": "code", "columns": {"price": "price"}}}
    with pytest.raises(CleanerError, match="more than once") as error:
        cc.clean_file(path, settings, "t", tmp_path / "out")
    assert "SECRETCODE" not in str(error.value)


# ---- client data files and Git ----

@pytest.mark.parametrize("name", ["leads.csv", "client files/leads.xlsx", "export.tsv", "contacts.txt", "list.tab",
                                  "old.xls", "people.json", "all.zip", "out/2026/profile.md"])
def test_git_ignores_client_data_left_in_the_folder(tmp_path, name):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text((ROOT / ".gitignore").read_text(encoding="utf-8"), encoding="utf-8")
    result = subprocess.run(["git", "-c", "core.excludesFile=", "check-ignore", "-q", name], cwd=tmp_path)
    assert result.returncode == 0


def test_git_still_takes_the_projects_own_files(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text((ROOT / ".gitignore").read_text(encoding="utf-8"), encoding="utf-8")
    for name in ["samples/new.csv", "samples/a/settings.json", "tests/x.xlsx", "clients/example_new.json",
                 "requirements.txt", "requirements-dev.txt", "START_HERE.txt", "clients/README.txt",
                 "src/cleaner/new.py", "docs/NEW.md"]:
        result = subprocess.run(["git", "-c", "core.excludesFile=", "check-ignore", "-q", name], cwd=tmp_path)
        assert result.returncode == 1, name


@pytest.mark.parametrize("name", ["contacts.txt", "list.tab"])
def test_guard_refuses_text_data_files(name):
    spec = importlib.util.spec_from_file_location("guard", ROOT / "tools" / "check_no_client_data.py")
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    assert guard.find_disallowed([name]) == [name]
    assert guard.find_disallowed(["requirements.txt", "requirements-dev.txt", "START_HERE.txt",
                                  "clients/README.txt"]) == []


# ---- the guide ----

def _guide():
    return (ROOT / "docs" / "CRM_JOB_GUIDE.md").read_text(encoding="utf-8")


def test_guide_installs_the_requirements():
    assert "python -m pip install -r requirements.txt" in _guide()


def test_guide_keeps_the_profile_inside_the_job_folder():
    command = next(line for line in _guide().splitlines()
                   if line.startswith("python -m cleaner ") and "--profile" in line)
    assert r"\input\client_leads.csv" in command and r'\output" --profile' in command


def test_guide_says_how_to_make_the_settings_file():
    assert r"suggested_settings.json" in _guide() and r"clients\acme.json" in _guide().split("## 4.")[0].split("## 3.")[1]


def test_guide_lists_every_kind_of_delivered_file():
    step = _guide().split("## 7.")[1].split("## 8.")[0]
    for pattern in PATTERNS:
        assert pattern.replace("export_*", "export_*") in step, pattern
