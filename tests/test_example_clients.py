"""The example client files in clients/ work on the sample files."""

import json

import cleaner.api as cc
from helpers import ROOT


def test_example_flag_duplicates_on_first_client_data(tmp_path):
    settings = json.loads((ROOT / "clients" / "example_flag_duplicates.json").read_text(encoding="utf-8"))
    result = cc.clean_file(ROOT / "samples" / "first_client_data.csv", settings, "example", tmp_path)
    assert (len(result["cleaned"]), len(result["review"]), len(result["errors"])) == (4, 7, 1)
