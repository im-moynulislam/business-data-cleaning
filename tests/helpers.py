"""Small helpers shared by the test files."""

import csv
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def write_csv(path, header, rows, encoding="utf-8"):
    with open(path, "w", newline="", encoding=encoding) as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def one(clean, value, **spec):
    """Clean a single cell and return the whole result."""
    return clean(["id", "v"], [["1", value]], {"v": spec})


def value_of(result):
    table = result["cleaned"] if len(result["cleaned"]) else result["review"]
    return table["v"].iloc[0]


STOCK = ["sku", "name", "qty", "price", "reorder", "date", "type", "shop"]


def item(sku="A", qty="10", price="5", reorder="3", day="2026-01-01", kind="in", shop="Dhaka", name="Pen"):
    return [sku, name, qty, price, reorder, day, kind, shop]


CUSTOMER_HEADER = ["customer_id", "name", "email", "phone", "city", "amount", "date"]


R = "review"


CUSTOMER = {"columns": {
    "customer_id": {"missing": R, "duplicate": R},
    "name": {"case": "title", "missing": "reject"},
    "email": {"type": "email", "case": "lower", "missing": R, "invalid": R, "duplicate": R},
    "phone": {"phone": True},
    "city": {"case": "title", "replace": {"Chittagong": "Chattogram"}},
    "amount": {"type": "number", "missing": R, "invalid": R, "negative": R},
    "date": {"type": "date", "standardise": True, "missing": R, "invalid": R,
             "date_formats": ["%d/%m/%Y", "%m-%d-%Y", "%d-%b-%Y"]},
}}


def customer(run, **change):
    row = dict(customer_id="C1", name="Rahim", email="r@x.com", phone="01711111111",
               city="Dhaka", amount="100", date="15/03/2026")
    row.update(change)
    return run(CUSTOMER_HEADER, [list(row.values())], CUSTOMER)


STOCK_HEADER = ["sku", "name", "qty", "price", "reorder", "date", "type", "warehouse"]


def entry_stock(run, rows, qty_type="number", price_type="number", **rules):
    settings = {
        "columns": {
            "qty": {"type": qty_type, "missing": R, "invalid": R},
            "price": {"type": price_type, "missing": R, "invalid": R},
            "date": {"type": "date", "standardise": True, "missing": R, "invalid": R},
        },
        "inventory": {"sku": "sku", "name": "name", "quantity": "qty", "price": "price",
                      "reorder": "reorder", "date": "date", **rules},
    }
    return run(STOCK_HEADER, rows, settings)


def entry(qty="10", price="100", sku="A", date="2026-01-01", reorder="5", kind="in", place="Dhaka"):
    return [sku, "Pen", qty, price, reorder, date, kind, place]


def first(result):
    return result["inventory"].iloc[0]
