"""Checks and fills values from a reference list such as a price list."""

import re
from collections import defaultdict
from pathlib import Path

from cleaner import paths
from cleaner.checks.problems import record_problem
from cleaner.constants import NUMBER_TYPES
from cleaner.errors import CleanerError
from cleaner.io.readers import normalize_header, read_table
from cleaner.rules.changes import merge_changes
from cleaner.rules.spelling import spelling_key


def resolve_reference_path(name):
    path = Path(name)
    options = [path] if path.is_absolute() else [Path.cwd() / path, paths.CLIENTS_DIR / path, paths.BASE_DIR / path]
    for option in options:
        if option.is_file():
            return option
    raise CleanerError(f"The reference file '{name}' was not found. Put it in the folder you run the program from, "
                       "in the clients folder, or write its full path in the settings.")


def load_reference(settings):
    rule = settings.get("reference")
    if not rule:
        return None
    table = read_table(resolve_reference_path(rule["file"]), rule.get("sheet"))
    table.columns = [normalize_header(c) for c in table.columns]
    table = table.apply(lambda column: column.str.strip())
    needed = [normalize_header(rule.get("key_column", rule["key"]))] + [normalize_header(c) for c in rule["columns"].values()]
    missing = [c for c in needed if c not in table.columns]
    if missing:
        raise CleanerError(f"The reference file has no column called {missing}. Its columns: {list(table.columns)}")
    return table


def with_reference_canonical(settings, ref):
    """Names and categories in the reference list are the correct spellings."""
    rule = settings["reference"]
    if not rule.get("canonical", True):
        return settings
    columns = {name: dict(spec) for name, spec in settings["columns"].items()}
    for data_column, ref_column in rule["columns"].items():
        spec = columns.get(data_column)
        if spec is None or spec.get("type", "text") in NUMBER_TYPES or spec.get("canonical") or data_column == rule["key"]:
            continue
        values = sorted({v for v in ref[normalize_header(ref_column)] if v})
        if values:
            spec["canonical"] = values
    return {**settings, "columns": columns}


def same_value(current, listed, tolerance):
    try:
        return abs(float(current) - float(listed)) <= tolerance
    except ValueError:
        return spelling_key(current) == spelling_key(listed)


def apply_reference(cleaned, original, changes, settings, ref):
    """Fill empty cells from the reference list and note where the line disagrees with it."""
    rule = settings["reference"]
    key = rule["key"]
    if key not in cleaned.columns:
        raise CleanerError(f"The reference list needs the column '{key}', which this file does not have.")
    key_column = normalize_header(rule.get("key_column", key))
    mapping = {d: normalize_header(r) for d, r in rule["columns"].items() if d in cleaned.columns}
    checks = {c: a for c, a in (rule.get("check") or {}).items() if c in mapping and a != "ignore"}
    tolerance = rule.get("tolerance", 0.5)
    listed = {}
    for _, line in ref.iterrows():
        k = line[key_column].casefold()
        if k and k in listed:
            raise CleanerError(f"The reference file lists a value of its column '{key_column}' more than once "
                               f"(second time on data row {len(listed) + 1}).")
        listed[k] = line
    by_name = defaultdict(set)
    name_column = rule.get("fill_key_from")
    if name_column in mapping:
        for line in listed.values():
            by_name[spelling_key(line[mapping[name_column]])].add(line[key_column])
    cleaned, updates, findings = cleaned.copy(), [], defaultdict(list)
    for row in cleaned.index:
        code = cleaned.at[row, key]
        if code == "" and name_column in mapping and cleaned.at[row, name_column] != "":
            options = by_name.get(spelling_key(cleaned.at[row, name_column]), set())
            if len(options) == 1:
                code = next(iter(options))
                cleaned.at[row, key] = code
                updates.append((row, key, code, "code filled in from the product name, using the reference list"))
        if code == "":
            continue
        line = listed.get(code.casefold())
        if line is None:
            findings[row].append((f"Unknown {key} {code} (not in the reference list)", rule.get("unknown_key", "review")))
            continue
        if code != line[key_column]:
            cleaned.at[row, key] = line[key_column]
            updates.append((row, key, line[key_column], "code written as in the reference list"))
        for data_column, ref_column in mapping.items():
            wanted, current = line[ref_column], cleaned.at[row, data_column]
            if current == "" and wanted != "" and rule.get("fill_missing", True):
                cleaned.at[row, data_column] = wanted
                updates.append((row, data_column, wanted, "empty value filled in from the reference list"))
            elif data_column in checks and current != "" and wanted != "" and not same_value(current, wanted, tolerance):
                if data_column == name_column:
                    reason = f"{key} {line[key_column]} belongs to a different product than '{current}' (the list says '{wanted}')"
                elif re.fullmatch(r"-?\d+(\.\d+)?", current) and re.fullmatch(r"-?\d+(\.\d+)?", wanted):
                    reason = f"{data_column} {current} differs from the list value {wanted} ({key} {code})"
                else:
                    reason = f"{data_column} '{current}' differs from the list value '{wanted}' ({key} {code})"
                findings[row].append((reason, checks[data_column]))
    return cleaned, merge_changes(changes, updates, original), findings


def add_reference_checks(findings, rejects, reviews, flags):
    for row, items in findings.items():
        for reason, action in items:
            record_problem(rejects, reviews, flags, [row], reason, action)
