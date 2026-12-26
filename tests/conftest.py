"""Fixtures shared by the test files."""

import csv

import pytest

import cleaner.api as cc
from helpers import STOCK, write_csv


@pytest.fixture(autouse=True)
def safe_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(cc.paths, "CLIENTS_DIR", tmp_path / "clients")
    monkeypatch.setattr(cc.paths, "BASE_DIR", tmp_path)


@pytest.fixture
def clean(tmp_path):
    def _clean(header, rows, columns, **extra):
        path = write_csv(tmp_path / "in.csv", header, rows)
        return cc.clean_file(path, {"columns": columns, **extra}, "t", tmp_path / "out")
    return _clean


@pytest.fixture
def stock(clean):
    def _stock(rows, columns=None, **rules):
        columns = columns or {"date": {"type": "date", "standardise": True}}
        inventory = {"sku": "sku", "name": "name", "quantity": "qty", "price": "price",
                     "reorder": "reorder", "date": "date", **rules}
        return clean(STOCK, rows, columns, inventory=inventory)
    return _stock


@pytest.fixture
def run(tmp_path):
    def _run(header, rows, settings):
        path = tmp_path / "input.csv"
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(rows)
        return cc.clean_file(path, settings, "test", tmp_path / "out")
    return _run
