"""Golden tests: the sample files must always give exactly the files stored in expected/.

If a change is meant to change the output, run  python tests/regenerate_golden.py ,
read the difference in git, and commit it together with the change.
"""

import json
from pathlib import Path

import pytest

import cleaner.api as cc
from helpers import ROOT

PROJECTS = ROOT / "samples" / "projects"


@pytest.mark.parametrize("name", ["customers", "inventory", "sales", "contacts", "leads"])
def test_sample_outputs_do_not_change(name, tmp_path, monkeypatch):
    folder = PROJECTS / name
    monkeypatch.chdir(folder)  # a price list named in the settings is found next to the input
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    result = cc.clean_file("input.csv", settings, name, tmp_path)
    expected = sorted((folder / "expected").glob("*.csv"))
    assert expected, "no expected files"
    written = sorted(p.name for p in Path(result["folder"]).glob("*.csv"))
    assert written == [p.name for p in expected]
    for want in expected:
        got = (Path(result["folder"]) / want.name).read_bytes()
        # Windows writes \r\n and Git may convert the stored files: only the content must match
        assert got.replace(b"\r\n", b"\n") == want.read_bytes().replace(b"\r\n", b"\n"), f"{want.name} changed"
