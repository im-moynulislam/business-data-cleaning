"""The built-in file types used when no client is named (--type)."""

BUILT_IN = {
    "sales": {
        "summary": "sales",
        "columns": {
            "order_id": {"missing": "reject", "duplicate": "reject", "compare": "exact"},
            "product": {"missing": "reject"},
            "quantity": {"type": "whole_number", "positive": True, "aliases": ["qty"],
                         "missing": "reject", "invalid": "reject"},
            "price": {"type": "number", "positive": True, "aliases": ["unit_price"],
                      "missing": "reject", "invalid": "reject"},
        },
    },
    "customers": {
        "columns": {
            "customer_id": {"missing": "reject", "duplicate": "reject", "compare": "exact"},
            "name": {"missing": "reject"},
            "email": {"type": "email", "missing": "flag", "invalid": "flag",
                      "duplicate": "flag"},
            "phone": {"required_column": False},
        },
        "duplicate_groups": [{"columns": ["email", "phone"], "action": "flag"}],
    },
}
