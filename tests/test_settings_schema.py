"""The settings documentation cannot fall behind the code."""

import ast
import json

import pytest

from cleaner.settings import schema
from helpers import ROOT

SRC = ROOT / "src" / "cleaner"


def test_settings_doc_is_up_to_date():
    written = (ROOT / "docs" / "SETTINGS.md").read_text(encoding="utf-8")
    assert written.strip() == schema.settings_reference().strip(), (
        "docs/SETTINGS.md is out of date: python -m cleaner.settings.schema > docs/SETTINGS.md")


def read_keys(variable, only=None):
    """Every  <variable>.get("key")  and  <variable>["key"]  written in the program (only: one file)."""
    found = set()
    paths = [SRC / only] if only else SRC.rglob("*.py")
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get"
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == variable
                    and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                found.add(node.args[0].value)
            if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == variable
                    and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str)):
                found.add(node.slice.value)
    return found


def test_every_column_setting_the_code_reads_is_documented():
    missing = read_keys("spec") - set(schema.COLUMN_KEYS)
    assert not missing, f"column settings read by the code but not in schema.py: {sorted(missing)}"


def test_every_inventory_setting_the_code_reads_is_documented():
    missing = read_keys("inv") - set(schema.INVENTORY_KEYS)
    assert not missing, f"inventory settings read by the code but not in schema.py: {sorted(missing)}"


def test_every_reference_setting_the_code_reads_is_documented():
    found = read_keys("rule", only="checks/reference.py")
    assert found, "the test no longer finds the reference settings: update it"
    assert not found - set(schema.REFERENCE_KEYS), sorted(found - set(schema.REFERENCE_KEYS))


def test_every_read_setting_the_code_reads_is_documented():
    found = read_keys("options", only="io/readers.py") | read_keys("options", only="io/sniff.py")
    assert found, "the test no longer finds the read settings: update it"
    assert not found - set(schema.READ_KEYS), sorted(found - set(schema.READ_KEYS))


def test_every_duplicate_group_setting_the_code_reads_is_documented():
    for variable, only in (("group", "checks/validate.py"), ("fuzzy", "checks/validate.py"), ("group", "settings/validate.py")):
        found = read_keys(variable, only=only)
        assert not found - set(schema.DUPLICATE_KEYS), sorted(found - set(schema.DUPLICATE_KEYS))


def sample_settings():
    return sorted((ROOT / "samples").rglob("settings.json")) + sorted((ROOT / "clients").glob("example_*.json"))


@pytest.mark.parametrize("path", sample_settings(), ids=lambda p: p.parent.name + "/" + p.name)
def test_every_setting_in_the_samples_is_documented_and_valid(path):
    import cleaner.api as cc
    settings = json.loads(path.read_text(encoding="utf-8"))
    cc.check_settings(settings)
    assert set(settings) <= set(schema.FILE_KEYS), set(settings) - set(schema.FILE_KEYS)
    for column, spec in settings["columns"].items():
        assert set(spec) <= set(schema.COLUMN_KEYS), (column, set(spec) - set(schema.COLUMN_KEYS))
    for key, table in (("inventory", schema.INVENTORY_KEYS), ("reference", schema.REFERENCE_KEYS), ("orders", schema.ORDERS_KEYS)):
        if key in settings:
            assert set(settings[key]) <= set(table), (key, set(settings[key]) - set(table))
    for rule in settings.get("checks", []):
        assert rule["type"] in schema.CHECK_KEYS
