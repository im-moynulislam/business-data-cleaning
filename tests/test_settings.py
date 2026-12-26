"""Settings: typos are refused, client files are saved and loaded."""

import pytest

import cleaner.api as cc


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
    cc.paths.CLIENTS_DIR.mkdir(exist_ok=True)
    (cc.paths.CLIENTS_DIR / "bad.json").write_text("{oops", encoding="utf-8")
    with pytest.raises(cc.CleanerError):
        cc.load_client("bad")
