"""Finding rows that are the same person or company written a little differently."""

from collections import defaultdict
from difflib import SequenceMatcher

from cleaner.rules.names import is_nickname_match
from cleaner.rules.unicode import words_only

# Words that do not tell two names apart. "Md" and "Mohammad" are written in many ways in Bangladesh.
TITLES = {"md", "mohd", "mohammad", "mohammed", "muhammad", "mohamed", "mr", "mrs", "ms", "miss", "dr", "prof",
          "late", "mst", "begum", "janab", "alhaj", "haji"}
COMPANY = {"ltd", "limited", "inc", "llc", "co", "company", "corp", "corporation", "pvt", "private", "plc", "pte",
           "llp", "gmbh", "bd", "bangladesh", "and", "the", "&"}
BLOCK_LIMIT = 400


def _clean_words(text, extra=()):
    """Lower case, no punctuation, no titles or company endings, keeping word order."""
    text = words_only(text.casefold())
    skip = TITLES | COMPANY | {w.casefold() for w in extra}
    words = [w for w in text.split() if w not in skip]
    return " ".join(words) if words else " ".join(text.split())


def normalise(text, extra=()):
    """Lower case, no punctuation, no titles or company endings, words in alphabetical order."""
    return " ".join(sorted(_clean_words(text, extra).split()))


def similarity(a, b):
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    if matcher.real_quick_ratio() < 0.5 or matcher.quick_ratio() < 0.5:
        return 0.0
    return matcher.ratio()


def block_keys(text):
    """Rows that share at least one key are compared. Keys are the first and last letters of the
    sorted words, so a typo in the middle of a name still lands in the same block."""
    words = text.split()
    keys = {text[:3], text[-3:]}
    keys.update(w[:3] for w in words)
    keys.update(w[-3:] for w in words if len(w) > 4)
    return {k for k in keys if k}


def similar_groups(df, columns, same, threshold, comparison_key, ignore_words=(), same_any=(),
                   skip_role_emails=False, email_columns=()):
    """Clusters of row labels (index values) that are similar. Returns (clusters, skipped blocks)."""
    from cleaner.rules.email_kinds import is_role
    email_set = set(email_columns)
    use_nicknames = bool(same or same_any)
    texts, ordered = {}, {}
    for row, values in zip(df.index, zip(*(df[c] for c in columns))):
        if all(v.strip() for v in values):
            cleaned = [_clean_words(v, ignore_words) for v in values]
            ordered[row] = cleaned
            texts[row] = " | ".join(" ".join(sorted(c.split())) for c in cleaned)
    exact = {c: comparison_key(df[c]) for c in list(same) + list(same_any)}
    if skip_role_emails and email_set:
        for c in set(same) | set(same_any):
            if c in email_set:
                exact[c] = exact[c].map(lambda v: "" if ("@" in str(v) and is_role(str(v).strip())) else v)
    blocks = defaultdict(list)
    for row, text in texts.items():
        group = tuple(exact[c][row] for c in same) if same else ()
        if same and any(g == "" for g in group):
            continue
        if same_any:
            # rows are compared only when they share a phone, an email ... (any one of them)
            for c in same_any:
                if exact[c][row] != "":
                    blocks[(group, (c, exact[c][row]))].append(row)
            continue
        for key in block_keys(text.replace(" | ", " ")):
            blocks[(group, key)].append(row)

    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    done, skipped = set(), 0
    for rows in blocks.values():
        if len(rows) < 2:
            continue
        if len(rows) > BLOCK_LIMIT:
            skipped += 1
            continue
        for i, first in enumerate(rows):
            for second in rows[i + 1:]:
                pair = (first, second)
                if pair in done:
                    continue
                done.add(pair)
                parts_a, parts_b = texts[first].split(" | "), texts[second].split(" | ")
                raw_a, raw_b = ordered[first], ordered[second]
                if all(similarity(a, b) >= threshold or (use_nicknames and is_nickname_match(ra, rb))
                       for a, b, ra, rb in zip(parts_a, parts_b, raw_a, raw_b)):
                    parent[find(first)] = find(second)
    clusters = defaultdict(list)
    for row in list(parent):
        clusters[find(row)].append(row)
    order = {row: i for i, row in enumerate(df.index)}
    return [sorted(rows, key=order.get) for rows in clusters.values() if len(rows) > 1], skipped
