"""30 random messy files, checked against a separate calculation."""

import random

import pytest

from helpers import entry, entry_stock


@pytest.mark.parametrize("seed", range(30))
def test_random_inventory_file(run, seed):
    rng = random.Random(seed)
    rows, units, value = [], 0, 0
    for _ in range(150):
        qty = rng.choice([str(rng.randint(1, 90)), str(rng.randint(1, 90)), "", "-6"])
        price = rng.choice([str(rng.randint(50, 2500)), str(rng.randint(50, 2500)), ""])
        date = rng.choice(["2026-03-15", "20/04/2026", "not recorded", ""])
        rows.append(entry(qty, price, sku=rng.choice("ABCD"), date=date))
        if qty and int(qty) >= 0:
            units += int(qty)
            if price:
                value += int(qty) * int(price)

    result = entry_stock(run, rows)
    assert len(result["cleaned"]) + len(result["review"]) + len(result["errors"]) == 150
    assert result["inventory"]["Quantity"].sum() == units
    assert result["inventory"]["Estimated stock value"].sum() == pytest.approx(value, abs=0.1)
    assert result["summary"]["Automatic Fixes"].iloc[0] == len(result["changes"])
