"""Row rules: calc, date_order, date_range, conditional, group_same, match."""

import ast
import operator
from collections import Counter, defaultdict
from datetime import date

import numpy as np
import pandas as pd

from cleaner.checks.problems import record_problem
from cleaner.checks.validate import comparison_key
from cleaner.errors import CleanerError
from cleaner.rules.dates import is_standard_date


CHECK_TYPES = ["calc", "date_order", "date_range", "conditional", "group_same", "match"]


BINARY_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def parse_formula(text, where="formula"):
    """Only + - * / ( ), numbers and column names are allowed. Returns (tree, column names used)."""
    try:
        tree = ast.parse(str(text), mode="eval")
    except SyntaxError:
        raise CleanerError(f'{where}: the formula "{text}" cannot be read. Example: quantity * unit_price - discount')
    names = set()

    def walk(node):
        if isinstance(node, ast.Expression):
            walk(node.body)
        elif isinstance(node, ast.BinOp) and type(node.op) in BINARY_OPERATORS:
            walk(node.left)
            walk(node.right)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            walk(node.operand)
        elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            pass
        elif isinstance(node, ast.Name):
            names.add(node.id)
        else:
            raise CleanerError(f'{where}: the formula "{text}" may only use + - * / ( ), numbers and column names.')

    walk(tree)
    return tree, names


def eval_formula(node, numbers):
    if isinstance(node, ast.Expression):
        return eval_formula(node.body, numbers)
    if isinstance(node, ast.BinOp):
        return BINARY_OPERATORS[type(node.op)](eval_formula(node.left, numbers), eval_formula(node.right, numbers))
    if isinstance(node, ast.UnaryOp):
        value = eval_formula(node.operand, numbers)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.Constant):
        return float(node.value)
    return numbers[node.id]


def show_number(value):
    value = float(value)
    return str(int(value)) if value.is_integer() else f"{value:.2f}"


def values_matching(series, wanted):
    """'filled', 'empty', one value or a list of values (capitals do not matter) -> True/False for each row."""
    if wanted == "filled":
        return series != ""
    if wanted == "empty":
        return series == ""
    options = wanted if isinstance(wanted, list) else [wanted]
    return series.str.strip().str.casefold().isin([str(o).strip().casefold() for o in options])


def text_matches(series, wanted):
    """For "match": a list of exact values, or {"starts_with": [...], "contains": [...], "ends_with": [...]}."""
    lower = series.str.strip().str.casefold()
    if not isinstance(wanted, dict):
        options = wanted if isinstance(wanted, list) else [wanted]
        return lower.isin([str(o).strip().casefold() for o in options])
    result = pd.Series(False, index=series.index)
    for how, words in wanted.items():
        for word in words:
            word = str(word).casefold()
            result |= {"starts_with": lower.str.startswith(word), "contains": lower.str.contains(word, regex=False),
                       "ends_with": lower.str.endswith(word)}[how]
    return result & (lower != "")


def run_checks(cleaned, settings, rejects, reviews, flags):
    for rule in settings.get("checks", []):
        action = rule.get("action", "review")
        if action == "ignore":
            continue
        kind = rule["type"]

        def report(rows, reason):
            record_problem(rejects, reviews, flags, rows, rule.get("reason") or reason, action)

        if kind == "calc":
            tolerance = rule.get("tolerance", 0.01)
            formulas = [parse_formula(t) for t in (rule.get("formulas") or [rule["formula"]])]
            names = {rule["target"]}.union(*(n for _, n in formulas))
            if not names <= set(cleaned.columns):
                continue
            numbers = {c: pd.to_numeric(cleaned[c], errors="coerce").astype(float) for c in names}
            results = [eval_formula(tree, numbers) for tree, _ in formulas]
            target = numbers[rule["target"]]
            usable = pd.Series(True, index=cleaned.index)
            for c in names:
                usable &= numbers[c].notna()
            fits = pd.Series(False, index=cleaned.index)
            for result in results:
                usable &= np.isfinite(result)
                fits |= (target - result).abs() <= tolerance
            for row in cleaned.index[usable & ~fits]:
                expected = " or ".join(show_number(r[row]) for r in results)
                reason = f"{rule['target']} is {show_number(target[row])}, but the calculation gives {expected}"
                record_problem(rejects, reviews, flags, [row], (rule.get("reason") + ": " if rule.get("reason") else "") + reason, action)
        elif kind == "date_order":
            first, then = rule["first"], rule["then"]
            if first not in cleaned.columns or then not in cleaned.columns:
                continue
            a, b = cleaned[first].str[:10], cleaned[then].str[:10]
            ok = a.map(is_standard_date) & b.map(is_standard_date)
            for row in cleaned.index[ok & (b < a)]:
                report([row], f"{then} ({b[row]}) is before {first} ({a[row]})")
        elif kind == "date_range":
            column = rule["column"]
            if column not in cleaned.columns:
                continue
            dates = cleaned[column].str[:10]
            valid = dates.map(is_standard_date)
            limit = lambda v: date.today().isoformat() if v == "today" else str(v)
            if "min" in rule:
                for row in cleaned.index[valid & (dates < limit(rule["min"]))]:
                    report([row], f"{column} {dates[row]} is before {limit(rule['min'])}")
            if "max" in rule:
                for row in cleaned.index[valid & (dates > limit(rule["max"]))]:
                    report([row], f"{column} {dates[row]} is after {limit(rule['max'])}")
        elif kind == "conditional":
            if not set(rule["if"]) | set(rule["then"]) <= set(cleaned.columns):
                continue
            applies = pd.Series(True, index=cleaned.index)
            for column, wanted in rule["if"].items():
                applies &= values_matching(cleaned[column], wanted)
            broken = {row: [] for row in cleaned.index[applies]}
            for column, wanted in rule["then"].items():
                series = cleaned[column]
                if isinstance(wanted, dict):
                    lower = series.str.casefold()
                    if "not_contains" in wanted:
                        ok = ~pd.concat([lower.str.contains(str(w).casefold(), regex=False)
                                         for w in wanted["not_contains"]], axis=1).any(axis=1)
                    else:
                        ok = pd.concat([lower.str.contains(str(w).casefold(), regex=False)
                                        for w in wanted["contains_any"]], axis=1).any(axis=1)
                else:
                    ok = values_matching(series, wanted)
                for row in cleaned.index[applies & ~ok]:
                    broken[row].append(f"{column} is '{series[row]}'" if series[row] else f"{column} is empty")
            for row, problems in broken.items():
                if problems:
                    report([row], f"{rule.get('reason') or 'Rule broken'}: " + ", ".join(problems))
        elif kind == "group_same":
            key, columns = rule["key"], rule["columns"]
            if key not in cleaned.columns or not set(columns) <= set(cleaned.columns):
                continue
            groups = defaultdict(list)
            for row, value in comparison_key(cleaned[key], "ignore_case").items():
                if value != "":
                    groups[value].append(row)
            cells = {c: cleaned[c].to_dict() for c in set(columns) | {key}}
            for rows in groups.values():
                if len(rows) < 2:
                    continue
                for column in columns:
                    seen = {r: " ".join(cells[column][r].casefold().split()) for r in rows if cells[column][r] != ""}
                    counts = Counter(seen.values()).most_common()
                    if len(counts) < 2:
                        continue
                    if counts[0][1] > counts[1][1] and not rule.get("all_rows"):
                        odd = [r for r, v in seen.items() if v != counts[0][0]]
                        usual = next(cells[column][r] for r, v in seen.items() if v == counts[0][0])
                        detail = f"usually '{usual}'"
                    else:
                        odd, detail = list(seen), "the rows disagree"
                    for row in odd:
                        report([row], f"{column} '{cells[column][row]}' is not the same on every row with {key} "
                                      f"{cells[key][rows[0]]} ({detail}; rows {', '.join(map(str, rows[:6]))})")
        elif kind == "match":
            tests = rule.get("any") or rule.get("all")
            if not set(tests) <= set(cleaned.columns):
                continue
            hits = [text_matches(cleaned[c], w) for c, w in tests.items()]
            mask = pd.concat(hits, axis=1).any(axis=1) if rule.get("any") else pd.concat(hits, axis=1).all(axis=1)
            cells = {c: cleaned[c].to_dict() for c in tests}
            for row in cleaned.index[mask]:
                report([row], "Matches a rule: " + ", ".join(f"{c} = '{cells[c][row]}'" for c in tests))
