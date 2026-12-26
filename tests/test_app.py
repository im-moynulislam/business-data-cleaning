"""The click form (app.py)."""

import json

import pytest

from helpers import ROOT


def form_script(app_path, name, data):
    import io
    import streamlit

    def fake_upload(*args, **kwargs):
        upload = io.BytesIO(data)
        upload.name = name
        return upload

    real = streamlit.file_uploader
    streamlit.file_uploader = fake_upload
    try:
        exec(compile(open(app_path, encoding="utf-8").read(), app_path, "exec"), {"__name__": "__main__"})
    finally:
        streamlit.file_uploader = real


def open_form(data, name="stock.csv"):
    testing = pytest.importorskip("streamlit.testing.v1")
    app = testing.AppTest.from_function(form_script, args=(str(ROOT / "app.py"), name, data), default_timeout=60)
    return app.run()


def test_form_inventory_job_with_untouched_types(tmp_path):
    app = open_form(b'sku,qty\nA,"1,200"\nA,5\n')
    assert not app.exception
    app.text_input[0].input("rahim")
    next(c for c in app.checkbox if "inventory report" in c.label).check()
    app.run()
    next(b for b in app.button if "clean the file" in b.label).click()
    app.run()
    assert not app.exception and not app.error
    assert {m.label: m.value for m in app.metric}["Total quantity"] == "1,205"
    saved = json.loads((tmp_path / "clients" / "rahim.json").read_text(encoding="utf-8"))
    assert saved["inventory"]["quantity"] == "qty"


def test_form_needs_a_client_name():
    app = open_form(b"a\n1\n")
    next(b for b in app.button if "clean the file" in b.label).click()
    app.run()
    assert app.error


def test_form_shows_a_broken_file_as_a_message():
    app = open_form(b"a,b\n1\n")
    assert not app.exception and app.error
