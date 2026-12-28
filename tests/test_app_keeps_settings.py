"""Saving from the form never throws away settings the form has no controls for."""

import json

import pytest

from helpers import ROOT, write_csv
from test_app import form_script


SETTINGS = {
    "columns": {
        "order_id": {"id_format": {"prefix": "ORD-", "digits": 6}},
        "phone": {"phone": "bd", "invalid": "review"},
        "sku": {},
        "price": {"type": "number"},
        "total": {"type": "number"},
        "status": {},
    },
    "reference": {"file": "prices.csv", "key": "sku", "columns": {"price": "price"}},
    "checks": [{"type": "calc", "target": "total", "formula": "price", "reason": "Total does not match"}],
    "summary": "orders",
    "orders": {"status": "status", "quantity": "price", "price": "price"},
}


def test_saving_keeps_reference_checks_orders_and_bangladeshi_phone(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    clients = tmp_path / "clients"
    clients.mkdir()
    (clients / "shop.json").write_text(json.dumps(SETTINGS), encoding="utf-8")
    write_csv(tmp_path / "prices.csv", ["sku", "price"], [["S1", "100"]])
    data = b"order_id,phone,sku,price,total,status\n101,+8801712345678,S1,100,100,Delivered\n"
    monkeypatch.chdir(tmp_path)
    app = testing.AppTest.from_function(form_script, args=(str(ROOT / "app.py"), "orders.csv", data), default_timeout=60).run()
    assert not app.exception
    app.selectbox[0].select("shop").run()
    next(b for b in app.button if "clean the file" in b.label).click()
    app.run()
    assert not app.exception and not app.error
    saved = json.loads((clients / "shop.json").read_text(encoding="utf-8"))
    for key in ("reference", "checks", "orders"):
        assert saved[key] == SETTINGS[key], key
    assert saved["summary"] == "orders"
    assert saved["columns"]["phone"]["phone"] == "bd"


def test_saving_keeps_similar_duplicates_derive_and_read_settings(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    settings = {"columns": {"name": {}, "phone": {"phone": "bd"}, "address": {}, "district": {"missing": "flag"}},
                "duplicate_groups": [{"columns": ["name"], "similar": 0.9, "same_any": ["phone"], "action": "review"}],
                "derive": [{"type": "bd_location", "from": "address", "district": "district", "division": "division"}],
                "read": {"header_row": "auto"}, "unicode_cleanup": True, "excel_report": False}
    clients = tmp_path / "clients"
    clients.mkdir()
    (clients / "leads.json").write_text(json.dumps(settings), encoding="utf-8")
    data = b"name,phone,address\nRahim,01712345678,Mirpur Dhaka\n"
    monkeypatch.chdir(tmp_path)
    app = testing.AppTest.from_function(form_script, args=(str(ROOT / "app.py"), "leads.csv", data), default_timeout=60).run()
    app.selectbox[0].select("leads").run()
    next(b for b in app.button if "Save settings only" in b.label).click()
    app.run()
    assert not app.exception and not app.error, [e.value for e in app.error]
    saved = json.loads((clients / "leads.json").read_text(encoding="utf-8"))
    for key in ("duplicate_groups", "derive", "read", "unicode_cleanup", "excel_report"):
        assert saved[key] == settings[key], key
    assert saved["columns"]["district"] == {"missing": "flag"}


def test_study_button_shows_problems_and_offers_settings(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    data = b"name,phone\nRahim,01712345678\nKarim,n/a\n"
    monkeypatch.chdir(tmp_path)
    app = testing.AppTest.from_function(form_script, args=(str(ROOT / "app.py"), "a.csv", data), default_timeout=60).run()
    next(b for b in app.button if b.label == "Study the file").click()
    app.run()
    assert not app.exception and not app.error


def test_saving_keeps_international_column_settings_and_merge_groups(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    settings = {"columns": {
        "first_name": {"case": "name", "strip_titles": True}, "email": {"type": "email", "email_typos": True, "role_email": "flag", "disposable_email": "review"},
        "phone": {"phone": "intl", "country_column": "country", "phone_format": "international"}, "company": {"company": True, "company_group": True, "keep_caps": ["BMW"]},
        "website": {"url": "https"}, "state": {"state": "abbr", "country_column": "country"}, "zip": {"postal_code": True, "country_column": "country"},
        "country": {"country": "iso2"}},
        "duplicate_groups": [{"columns": ["email"], "action": "merge", "survivor": "most_complete", "on_conflict": "review", "ignore_columns": ["phone"]}]}
    clients = tmp_path / "clients"
    clients.mkdir()
    (clients / "intl.json").write_text(json.dumps(settings), encoding="utf-8")
    data = b"first_name,email,phone,company,website,state,zip,country\nAnn,a@x.com,+14155552671,Acme,x.com,CA,94105,US\n"
    monkeypatch.chdir(tmp_path)
    app = testing.AppTest.from_function(form_script, args=(str(ROOT / "app.py"), "intl.csv", data), default_timeout=60).run()
    app.selectbox[0].select("intl").run()
    next(b for b in app.button if "Save settings only" in b.label).click()
    app.run()
    assert not app.exception and not app.error, [e.value for e in app.error]
    saved = json.loads((clients / "intl.json").read_text(encoding="utf-8"))
    for column, spec in settings["columns"].items():
        for key, value in spec.items():
            assert saved["columns"][column].get(key) == value, (column, key)
    assert saved["duplicate_groups"][0] == settings["duplicate_groups"][0]
