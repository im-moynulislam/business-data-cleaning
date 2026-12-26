"""Matching the columns of a file to the columns in the settings."""

from cleaner.errors import CleanerError
from cleaner.io.readers import normalize_header
from cleaner.settings.builtin import BUILT_IN


def match_columns(file_columns, settings):
    """Return ({header in file: settings name}, [required columns not found])."""
    available = {normalize_header(c): c for c in file_columns}
    mapping, missing = {}, []
    for name, spec in settings["columns"].items():
        for candidate in [name] + spec.get("aliases", []):
            found = available.get(normalize_header(candidate))
            if found is not None and found not in mapping:
                mapping[found] = name
                break
        else:
            if spec.get("required_column", True):
                missing.append(name)
    return mapping, missing


def detect_type(file_columns):
    matches = [name for name, s in BUILT_IN.items() if not match_columns(file_columns, s)[1]]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise CleanerError(f"The file matches several types: {matches}. Use --type or --client.")
    raise CleanerError(
        f"I don't recognise this file. Its columns are: {list(file_columns)}\n"
        "Create settings for this client in the form (streamlit run app.py),\n"
        "or use --client <name> if you already made them.")
