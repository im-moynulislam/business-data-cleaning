"""The command line."""

import sys

import pytest

import cleaner.api as cc
from helpers import write_csv


def command(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["clean_csv.py", *map(str, args)])
    cc.main()


def test_command_line(tmp_path, monkeypatch, capsys):
    path = write_csv(tmp_path / "c.csv", ["customer_id", "name", "email"], [["1", "A", "a@b.com"]])
    command(monkeypatch, path, tmp_path / "out")
    assert "Reports saved in" in capsys.readouterr().out
    cc.save_client("rahim", {"columns": {"name": {}}})
    command(monkeypatch, path, tmp_path / "out", "--client", "rahim")
    assert list((tmp_path / "out" / "rahim").iterdir())


def test_command_line_error(tmp_path, monkeypatch, capsys):
    with pytest.raises(SystemExit) as stop:
        command(monkeypatch, tmp_path / "none.csv")
    assert stop.value.code == 1 and "Error:" in capsys.readouterr().out
