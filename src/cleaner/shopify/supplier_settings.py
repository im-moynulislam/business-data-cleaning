"""Load, validate, merge and save supplier file settings (JSON).

Allowed keys: sku_column, price_column, stock_column, sheet, header_row,
plus_means_minimum, in_stock_quantity, columns."""

import json
from pathlib import Path

from cleaner.errors import CleanerError

ALLOWED_KEYS = frozenset({
    "sku_column",
    "price_column",
    "stock_column",
    "sheet",
    "header_row",
    "plus_means_minimum",
    "in_stock_quantity",
    "columns",
})


def parse_header_row(value):
    """Parse header_row as 'auto', None, or a positive integer."""
    if value is None or value == "auto":
        return value
    if isinstance(value, bool):
        raise CleanerError("The header_row setting must be 'auto' or a positive whole number.")
    try:
        number = int(str(value).strip())
    except ValueError as error:
        raise CleanerError("The header_row setting must be 'auto' or a positive whole number.") from error
    if number < 1:
        raise CleanerError("The header_row setting must be 'auto' or a positive whole number.")
    return number


def validate_supplier_settings(data):
    """Validate a settings dict and reject any unknown keys."""
    if not isinstance(data, dict):
        raise CleanerError("The supplier settings file must hold a JSON object.")
    unknown = sorted(set(data) - ALLOWED_KEYS)
    if unknown:
        raise CleanerError(
            f"Unknown key(s) in supplier settings: {', '.join(unknown)}."
        )
    cleaned = dict(data)
    for key in ("sku_column", "price_column", "stock_column", "sheet"):
        if cleaned.get(key) is not None and not isinstance(cleaned[key], str):
            raise CleanerError(f"The {key} setting must be text.")
    if "header_row" in cleaned:
        cleaned["header_row"] = parse_header_row(cleaned["header_row"])
    if "plus_means_minimum" in cleaned and not isinstance(cleaned["plus_means_minimum"], bool):
        raise CleanerError("The plus_means_minimum setting must be true or false.")
    if "in_stock_quantity" in cleaned and cleaned["in_stock_quantity"] is not None:
        if isinstance(cleaned["in_stock_quantity"], bool) or not isinstance(cleaned["in_stock_quantity"], int):
            raise CleanerError("The in_stock_quantity setting must be a non-negative whole number or null.")
        if cleaned["in_stock_quantity"] < 0:
            raise CleanerError("The in_stock_quantity setting must be a non-negative whole number or null.")
    if "columns" in cleaned and cleaned["columns"] is not None:
        if not isinstance(cleaned["columns"], list) or not all(isinstance(c, str) for c in cleaned["columns"]):
            raise CleanerError("The columns setting must be a list of column name strings.")
    return cleaned


def load_supplier_settings(path):
    """Read and validate a supplier settings JSON file."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))  # Notepad adds a BOM
    except OSError as error:
        raise CleanerError(f"Could not read supplier settings file '{path.name}'.") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CleanerError(f"The supplier settings file '{path.name}' is not valid JSON.") from error
    return validate_supplier_settings(raw)


def save_supplier_settings(path, settings):
    """Write validated supplier settings as clean UTF-8 JSON."""
    path = Path(path)
    cleaned = validate_supplier_settings({k: v for k, v in settings.items() if k in ALLOWED_KEYS})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cleaned, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def check_expected_columns(actual_columns, expected_columns):
    """Stop if the supplier file columns differ from the expected list.

    Column names are allowed in this error message.
    """
    if expected_columns is None:
        return
    actual = list(actual_columns)
    expected = list(expected_columns)
    if sorted(actual) == sorted(expected):  # columns are found by name, so order is free
        return
    missing = [c for c in expected if c not in actual]
    added = [c for c in actual if c not in expected]
    parts = []
    if missing:
        parts.append(f"missing: {', '.join(missing)}")
    if added:
        parts.append(f"added: {', '.join(added)}")
    if not parts:
        parts.append("a column appears a different number of times")
    raise CleanerError(
        "The supplier file columns do not match the saved supplier settings "
        f"({'; '.join(parts)})."
    )
