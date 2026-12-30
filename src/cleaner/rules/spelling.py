"""Spelling keys and closest-value matching for canonical lists."""

import os
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher

from cleaner.rules.changes import merge_changes
from cleaner.rules.unicode import keeps_meaning, marked_parts


def spelling_key(text):
    """Capitals, extra spaces, dashes and dots do not matter: 'A.B.C  Traders' -> 'abc traders'.
    Vowel signs, accents and symbols such as C# or C++ do matter."""
    text = unicodedata.normalize("NFC", str(text).casefold())
    out = []
    for i, ch in enumerate(text):
        if ch.isalnum() or ch.isspace() or unicodedata.category(ch)[0] == "M" or keeps_meaning(text, i):
            out.append(ch)
        elif ch in "-_":
            out.append(" ")
        elif ch == "&":
            out.append(" and ")
    return " ".join("".join(out).split())


def closest_key(key, known, cutoff=0.8, margin=0.05):
    """The one key in `known` that clearly looks like `key`, or None.
    Two close candidates (a tie) mean None: it is better to leave a value than to guess."""
    if key in known:
        return key
    scores = []
    for other in known:
        if marked_parts(other) != marked_parts(key):
            continue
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


_NEGATION_PREFIXES = ("un", "not", "non", "in", "dis")


def _changes_negation(a, b):
    """True if one value adds or removes a negation word or prefix relative to the other."""
    wa, wb = a.split(), b.split()
    neg_words = set(_NEGATION_PREFIXES)
    if bool(neg_words & set(wa)) != bool(neg_words & set(wb)):
        return True
    if len(wa) == len(wb):
        for x, y in zip(wa, wb):
            if x == y:
                continue
            short, long = (x, y) if len(x) <= len(y) else (y, x)
            if any(long == p + short for p in _NEGATION_PREFIXES):
                return True
    return False


def _is_clear_one_letter_typo(key, other, min_len=5):
    """True for a change of spacing only, or one wrong or swapped letter in a longer word, with no negation change."""
    if key.replace(" ", "") == other.replace(" ", "") and not {"no", "not"} & set(f"{key} {other}".split()):
        return True
    if marked_parts(key) != marked_parts(other):  # a vowel sign, accent or symbol is not a typo
        return False
    if _changes_negation(key, other) or min(len(key), len(other)) < min_len or not (lev(key, other) == 1 or _swapped(key, other)):
        return False
    wa, wb = key.split(), other.split()
    if len(wa) == len(wb):
        diffs = [(a, b) for a, b in zip(wa, wb) if a != b]
        if len(diffs) == 1 and len(diffs[0][1]) < (4 if _swapped(key, other) else min_len):  # length of the correct word
            return False
    return True


def _swapped(a, b):
    """True if b is a with two neighbouring letters swapped (Googel / Google)."""
    diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    return (len(a) == len(b) and len(diff) == 2 and diff[1] == diff[0] + 1
            and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])


def closest_canonical_key(key, known):
    """Return the exact spelling_key match, or the unique clear one-letter typo of a longer word, else None."""
    if key in known:
        return key
    hits = [other for other in known if _is_clear_one_letter_typo(key, other)]
    return hits[0] if len(hits) == 1 else None


def apply_canonical(cleaned, original, changes, settings):
    """Columns with "canonical": change capitals, spacing, punctuation and clear one-letter typos only."""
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
                near = closest_canonical_key(k, known)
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
                hit = closest_canonical_key(spelling_key(value), known)
                answers[value] = known[hit] if hit is not None and known[hit] != value else None
            if answers[value] is not None:
                changed[row] = answers[value]
                updates.append((row, column, answers[value], f"changed to the usual spelling: {value} -> {answers[value]}"))
        if changed:  # one write per column: single-cell writes into a big table are very slow
            cleaned.loc[list(changed), column] = list(changed.values())
    return cleaned, merge_changes(changes, updates, original)


def _words(value):
    return unicodedata.normalize("NFC", " ".join(str(value).split()).casefold())


def lev(a, b):
    """Number of single-letter changes between two words."""
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]
