"""The way the program is put together: modules import, old entry points still work."""

import importlib
import pkgutil
import subprocess
import sys

import cleaner
from helpers import ROOT


def test_every_module_imports_on_its_own():
    for info in pkgutil.walk_packages(cleaner.__path__, "cleaner."):
        importlib.import_module(info.name)


def test_no_module_is_huge():
    # a module that keeps growing should be split before it becomes the next clean_csv.py
    for path in (ROOT / "src" / "cleaner").rglob("*.py"):
        lines = len(path.read_text(encoding="utf-8").splitlines())
        assert lines <= 700, f"{path.name} has {lines} lines: split it"


def test_api_offers_every_public_name():
    import cleaner.api as api
    for name in ("clean_file", "check_settings", "load_client", "save_client", "read_table", "CleanerError", "BUILT_IN"):
        assert hasattr(api, name)
    for name in api.__all__:
        assert hasattr(api, name), name


def test_old_entry_point_still_works():
    result = subprocess.run([sys.executable, str(ROOT / "clean_csv.py"), "--help"], capture_output=True, text=True)
    assert result.returncode == 0 and "--client" in result.stdout


def test_python_dash_m_cleaner_works():
    result = subprocess.run([sys.executable, "-m", "cleaner", "--help"], capture_output=True, text=True,
                            env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")})
    assert result.returncode == 0 and "--client" in result.stdout


def test_import_clean_csv_gives_the_old_names():
    sys.path.insert(0, str(ROOT))
    try:
        old = importlib.import_module("clean_csv")
        assert callable(old.clean_file) and callable(old.main)
    finally:
        sys.path.remove(str(ROOT))
def test_structure_doc_mentions_every_folder_and_module():
    text = (ROOT / "docs" / "STRUCTURE.md").read_text(encoding="utf-8")
    for path in sorted((ROOT / "src" / "cleaner").iterdir()):
        if path.name.startswith("__") or path.suffix not in ("", ".py"):
            continue
        assert path.stem in text, f"docs/STRUCTURE.md does not mention {path.name}"
