"""Spelling keys and closest-value matching for canonical lists."""

import os
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher

from cleaner.rules.changes import merge_changes


def spelling_key(text):
    """Capitals, extra spaces, dashes and dots do not matter: 'A.B.C  Traders' -> 'abc traders'."""
    text = str(text).casefold().replace("-", " ").replace("_", " ")
    return " ".join(re.sub(r"[^\w\s]", "", text).split())


def closest_key(key, known, cutoff=0.8, margin=0.05):
    """The one key in `known` that clearly looks like `key`, or None.
    Two close candidates (a tie) mean None: it is better to leave a value than to guess."""
    if key in known:
        return key
    scores = []
    for other in known:
        score = SequenceMatcher(None, key, other).ratio()
        shorter = min(len(key), len(other))
        common = len(os.path.commonprefix([key, other]))
        if shorter >= 4 and common >= max(4, 0.75 * shorter):
            score = max(score, 0.9)
        if score >= cutoff:
            scores.append((score, other))
    scores.sort(reverse=True)
    if scores and (len(scores) == 1 or scores[0][0] - scores[1][0] >= margin):
        return scores[0][1]
    return None


def apply_canonical(cleaned, original, changes, settings):
    """Columns with "canonical": change spelling variants to the correct value."""
    cleaned, updates = cleaned.copy(), []
    for column, spec in settings["columns"].items():
        canon = spec.get("canonical")
        if not canon or column not in cleaned.columns:
            continue
        filled = cleaned[column][cleaned[column] != ""]
        if canon == "auto":
            groups = defaultdict(Counter)
            for value, count in Counter(filled).items():
                groups[spelling_key(value)][value] += count
            floor = max(3, 0.01 * len(filled))
            ranked = sorted(((k, c) for k, c in groups.items() if sum(c.values()) >= floor and k),
                            key=lambda kc: (-sum(kc[1].values()), kc[0]))
            known = {}
            for k, c in ranked:  # a frequent misspelling (Partnr) is not a correct value when a much commoner one is close
                near = closest_key(k, known)
                if near is not None and sum(groups[near].values()) >= 3 * sum(c.values()):
                    continue
                known[k] = sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        else:
            known = {spelling_key(c): c.strip() for c in canon}
        if not known:
            continue
        answers, changed = {}, {}  # the answer depends only on the value, and values repeat a lot
        for row, value in filled.items():
            if value not in answers:
                hit = closest_key(spelling_key(value), known)
                answers[value] = known[hit] if hit is not None and known[hit] != value else None
            if answers[value] is not None:
                changed[row] = answers[value]
                updates.append((row, column, answers[value], f"changed to the usual spelling: {value} -> {answers[value]}"))
        if changed:  # one write per column: single-cell writes into a big table are very slow
            cleaned.loc[list(changed), column] = list(changed.values())
    return cleaned, merge_changes(changes, updates, original)


def _words(value):
    return " ".join(str(value).split()).casefold()


def lev(a, b):
    """Number of single-letter changes between two words."""
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]
