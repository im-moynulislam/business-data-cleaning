"""The mistakes a client found, so they never come back."""

from helpers import entry, entry_stock


MESSY = [
    entry("10", "100", date="15 March 2026"),   # fine
    entry("5", "", date="20/03/2026"),          # review: no price, but the date is valid
    entry("5", "", sku="", date="nonsense"),    # review: SKU to fill, date invalid
    entry("7", "90", sku="  ", date="21/03/2026"),  # SKU is only spaces
]


def test_valid_dates_are_converted_in_the_review_file(run):
    assert "2026-03-20" in list(entry_stock(run, MESSY, fill_sku=True)["review"]["date"])


def test_invalid_dates_are_left_alone(run):
    assert "nonsense" in list(entry_stock(run, MESSY, fill_sku=True)["review"]["date"])


def test_filled_sku_appears_in_the_output(run):
    result = entry_stock(run, MESSY, fill_sku=True)
    assert (result["review"]["sku"] == "A").all()
    assert (result["cleaned"]["sku"] == "A").all()


def test_no_cell_is_logged_twice(run):
    log = entry_stock(run, MESSY, fill_sku=True)["changes"]
    assert not log.duplicated(["source_row", "column"]).any()


def test_unchanged_values_are_not_logged(run):
    log = entry_stock(run, MESSY, fill_sku=True)["changes"]
    assert (log["old_value"] != log["new_value"]).all()


def test_every_logged_value_matches_the_output_file(run):
    result = entry_stock(run, MESSY, fill_sku=True)
    output = {}
    for name in ["cleaned", "review"]:
        output.update(result[name].set_index("_source_row").to_dict("index"))
    for change in result["changes"].itertuples():
        assert output[change.source_row][change.column] == change.new_value
