"""Rewrite samples/projects/*/expected/ with what the CURRENT code produces.

Only do this when you MEANT to change the output. Then read the difference in git
(git diff samples/projects) before you commit.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import cleaner.api as cc  # noqa: E402

for name in ("customers", "inventory", "sales", "contacts", "leads"):
    folder = ROOT / "samples" / "projects" / name
    os.chdir(folder)
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        result = cc.clean_file("input.csv", settings, name, tmp)
        expected = folder / "expected"
        shutil.rmtree(expected, ignore_errors=True)
        expected.mkdir()
        for path in sorted(Path(result["folder"]).glob("*.csv")):
            shutil.copy(path, expected / path.name)
    print(name, "rewritten")
