"""Things that stopped or confused the owner during the practice jobs (all rows are made up)."""

import csv
import json
from pathlib import Path

import pytest

from cleaner import cli, client_report, crm_job, exports, merge_map, merge_review, paths
from cleaner.errors import CleanerError
from cleaner.jobs import add_files, new_job
from cleaner.settings.load import load_client

HEADER = ["first_name", "last_name", "email", "company"]
ROWS = [["Ada", "Testperson", "ada@example.invalid", "Made Up Works"],
        ["Bo", "Sample", "bo@example.invalid", "Invented Co"]]
TITLES = [["SECRET TITLE ONE"], ["SECRET TITLE TWO"], ["SECRET TITLE THREE"], ["SECRET TITLE FOUR"]]
SETTINGS = {"columns": {c: {} for c in HEADER}}


def _csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle).writerows(rows)
    return path


def _titled(tmp_path):
    padded = [t + [""] * 3 for t in TITLES]
    return _csv(tmp_path / "titled.csv", padded + [HEADER] + ROWS)


def _run_cli(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["clean", *map(str, args)])
    cli.main()


def test_settings_file_with_bom_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "CLIENTS_DIR", tmp_path)
    (tmp_path / "bom.json").write_text(json.dumps(SETTINGS), encoding="utf-8-sig")
    assert load_client("bom") == SETTINGS
    (tmp_path / "bad.json").write_text('{\n"columns" {}\n}', encoding="utf-8-sig")
    with pytest.raises(CleanerError, match="line 2"):
        load_client("bad")


def test_profile_finds_header_below_title_lines(tmp_path, monkeypatch, capsys):
    _run_cli(monkeypatch, _titled(tmp_path), tmp_path / "out", "--profile")
    out = capsys.readouterr().out
    assert "file rows 1-4" in out and "SECRET" not in out
    suggested = next((tmp_path / "out").rglob("suggested_settings.json"))
    data = json.loads(suggested.read_text(encoding="utf-8"))
    assert data["read"]["header_row"] == "auto" and set(HEADER) <= set(data["columns"])
    assert "SECRET" not in (suggested.parent / "profile.md").read_text(encoding="utf-8")


def test_profile_keeps_original_error_when_auto_cannot_help(tmp_path, monkeypatch, capsys):
    bad = _csv(tmp_path / "twice.csv", [["email", "email"], ["a@example.invalid", "b@example.invalid"]])
    with pytest.raises(SystemExit):
        _run_cli(monkeypatch, bad, tmp_path / "out", "--profile")
    assert "more than once" in capsys.readouterr().out


def test_normal_cleaning_suggests_header_row_auto(tmp_path, monkeypatch, capsys):
    with pytest.raises(SystemExit):
        _run_cli(monkeypatch, _titled(tmp_path), tmp_path / "out")
    assert "--header-row auto" in capsys.readouterr().out


@pytest.mark.parametrize("extra", [[], ["--profile"]])
def test_command_line_prints_full_paths(tmp_path, monkeypatch, capsys, extra):
    monkeypatch.chdir(tmp_path)
    _csv(tmp_path / "leads.csv", [HEADER] + ROWS)
    monkeypatch.setattr(paths, "CLIENTS_DIR", tmp_path)
    (tmp_path / "made_up.json").write_text(json.dumps(SETTINGS), encoding="utf-8")
    _run_cli(monkeypatch, "leads.csv", "out", *(extra or ["--client", "made_up"]))
    line = next(line for line in capsys.readouterr().out.splitlines() if "saved in" in line)
    folder = Path(line.split(": ", 1)[1])
    assert folder.is_absolute() and folder.is_dir()


def _job(tmp_path, rows):
    job = new_job("Test Co", root=tmp_path / "jobs with space")
    add_files(job, [_csv(tmp_path / "leads.csv", [HEADER] + rows)])
    return job


def _labelled_paths(out):
    """{label: path} for the file list printed at the end of a job."""
    block = out.split("Your files", 1)[1]
    return dict(line.strip().split(": ", 1) for line in block.splitlines() if ": " in line)


@pytest.mark.parametrize("merging", [False, True])
def test_job_ends_with_what_each_file_is(tmp_path, monkeypatch, capsys, merging):
    settings = {"columns": {c: {} for c in HEADER}}
    if merging:
        settings["columns"]["email"] = {"type": "email"}
        settings["duplicate_groups"] = [{"columns": ["email"], "action": "merge"}]
    monkeypatch.setattr(crm_job, "load_client", lambda name: settings)
    job = _job(tmp_path, ROWS + [ROWS[0]] if merging else ROWS)
    monkeypatch.chdir(job.parent)
    assert crm_job.main([job.name, "--client", "test_co", "--target", "hubspot"]) == 0
    out = capsys.readouterr().out
    files = _labelled_paths(out)
    review = Path(files["Rows to review"])
    assert review.is_absolute() and review.is_file() and review.name.endswith("_review.csv")
    assert review.name != "merge_review.csv"
    merges = files["Merges to check"]
    if merging:
        assert Path(merges).is_absolute() and Path(merges).name == "merge_review.csv"
    else:
        assert merges == "no merges, nothing to check"
    assert "example.invalid" not in out


def test_helper_commands_print_full_paths(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(crm_job, "load_client", lambda name: SETTINGS)
    job = _job(tmp_path, ROWS)
    assert crm_job.main([str(job), "--client", "test_co", "--target", "hubspot"]) == 0
    run = next(p for p in (job / "output" / "test_co").iterdir())
    monkeypatch.chdir(run.parent)
    capsys.readouterr()
    for tool in (merge_review, merge_map, client_report):
        assert tool.main([run.name]) == 0
        assert str(run.resolve()) in capsys.readouterr().out, tool.__name__
    assert exports.main([run.name, "--target", "hubspot"]) == 0
    assert str(run.resolve() / "export_hubspot.csv") in capsys.readouterr().out
    assert crm_job.main([str(job), "--approve"]) == 0
    assert str((job / "deliver").resolve()) in capsys.readouterr().out


@pytest.mark.parametrize("name", ["CRM_JOB_GUIDE.md", "CLIENT_NOTE.md"])
def test_documents_explain_how_to_open_csv_in_excel(name):
    text = (Path(__file__).resolve().parent.parent / "docs" / name).read_text(encoding="utf-8")
    for phrase in ("From Text/CSV", "Transform Data", "Text", "Never save over"):
        assert phrase in text, phrase
