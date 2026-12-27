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
