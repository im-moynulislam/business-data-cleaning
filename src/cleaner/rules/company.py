"""Company names: one way to write the legal ending (Ltd, Inc, GmbH ...), tidy capitals, one spelling per company."""

import re
from collections import Counter

from cleaner.rules.changes import merge_changes

# canonical ending -> other ways it is written (lower case, without dots)
ENDINGS = {
    "Inc": ["inc", "incorporated"], "LLC": ["llc", "l l c", "limited liability company"],
    "Ltd": ["ltd", "limited"], "Pty Ltd": ["pty ltd", "proprietary limited", "pty limited"],
    "PLC": ["plc", "public limited company"], "Corp": ["corp", "corporation"], "Co": ["co", "company"],
    "LLP": ["llp"], "LP": ["lp"], "GmbH": ["gmbh", "g m b h"], "AG": ["ag"], "KG": ["kg"], "UG": ["ug"],
    "SA": ["sa", "s a"], "SAS": ["sas"], "SARL": ["sarl", "s a r l"], "SL": ["sl", "s l"], "BV": ["bv", "b v"],
    "NV": ["nv", "n v"], "AB": ["ab"], "AS": ["as"], "ApS": ["aps"], "Oy": ["oy"], "SpA": ["spa", "s p a"],
    "Srl": ["srl", "s r l"], "Pvt Ltd": ["pvt ltd", "private limited", "pvt limited", "p ltd"],
    "Sdn Bhd": ["sdn bhd", "sdn bhd"], "Pte Ltd": ["pte ltd", "pte limited"], "KK": ["kk", "k k"],
    "OOO": ["ooo"], "Ltda": ["ltda", "limitada"], "SRO": ["sro", "s r o"], "Sp z oo": ["sp z oo", "sp z o o"],
}
ENDING_OF = {}
for _canon, _others in ENDINGS.items():
    for _other in _others + [_canon.lower()]:
        ENDING_OF[_other] = _canon
ENDING_OF.update({k.replace(" ", ""): v for k, v in list(ENDING_OF.items()) if " " in k and len(k.replace(" ", "")) <= 4})
MAX_WORDS = 3  # the longest ending, "limited liability company"
SMALL_WORDS = {"and", "of", "the", "for", "de", "du", "la", "le", "von", "van", "der", "&", "y", "e", "und", "et"}
ACRONYMS_UPPER = {"USA", "UK", "IT", "HR", "AI", "BMW", "IBM", "HP", "SAP", "GM", "UPS", "TV", "PR", "DNA", "KFC", "BBC", "AT&T"}


def _tokens(text):
    return text.replace("&", " & ").split()


def split_ending(text):
    """('Acme Industries', 'Inc') for 'ACME Industries, Inc.'. ending is '' when there is none."""
    cleaned = re.sub(r"[,;]+", " ", text).strip()
    words = cleaned.split()
    for size in range(min(MAX_WORDS + 1, len(words) - 1), 0, -1):
        tail = " ".join(words[-size:])
        key = re.sub(r"[.\s]+", " ", tail.lower()).strip()
        compact = re.sub(r"[.\s]+", "", tail.lower())
        for found in (key, compact):
            if found in ENDING_OF:
                return " ".join(words[:-size]).strip(" ,"), ENDING_OF[found]
    return cleaned, ""


def _case_word(word, keep_caps):
    if word.upper() in keep_caps:
        return word.upper()
    if re.fullmatch(r"[^aeiouAEIOU\W\d_]{2,4}", word) and word.isupper() and word.lower() not in SMALL_WORDS:
        return word  # HP, SKF, BMW: no vowels, kept as written
    if "'" in word or "-" in word:
        return re.sub(r"(^|[-'])([^\W\d_])", lambda m: m.group(1) + m.group(2).upper(), word.lower())
    return word[:1].upper() + word[1:].lower()


def company_name(value, keep_caps=(), drop_the=False):
    """Tidy a company name. A name that already mixes capital and small letters keeps its capitals."""
    keep = {w.upper() for w in keep_caps} | ACRONYMS_UPPER
    name, ending = split_ending(" ".join(value.split()))
    if drop_the and re.match(r"(?i)the\s+\S", name):
        name = name[4:].lstrip()
    name = re.sub(r"\s*&\s*", " & ", name).strip()
    if name and (name == name.upper() or name == name.lower()):
        words = name.split()
        name = " ".join(w.lower() if (i and w.lower() in SMALL_WORDS) else _case_word(w, keep) for i, w in enumerate(words))
    return f"{name} {ending}".strip() if ending else name


def company_key(value):
    """What makes two spellings of a company the same company."""
    name, ending = split_ending(" ".join(value.split()))
    key = re.sub(r"[^\w\s&]", " ", name.casefold()).replace("&", " and ")
    # the legal ending is part of the identity: Apex Industries Pvt Ltd and Apex Industries GmbH are two companies
    return " ".join(w for w in key.split() if w not in ("the",)) + "|" + ending


def consolidate(values):
    """{row: spelling} for the rows whose spelling differs from the most common spelling of the same company.
    A name without a legal ending (e.g. 'Acme') joins a full form (e.g. 'Acme Inc') only when
    exactly one legal ending exists for that base name in the file."""
    groups = {}
    for row, value in values.items():
        if value:
            groups.setdefault(company_key(value), []).append((row, value))
    changes = {}
    by_base = {}
    for key, members in groups.items():
        counts = Counter(v for _, v in members)
        best = max(counts, key=lambda v: (counts[v], v == company_name(v), -len(v)))
        base, ending = key.rsplit("|", 1)
        if base and ending:
            by_base.setdefault(base, []).append(best)
        if len(counts) >= 2:
            for row, value in members:
                if value != best:
                    changes[row] = best
    for key, members in groups.items():
        base, ending = key.rsplit("|", 1)
        if not ending and base in by_base and len(by_base[base]) == 1:
            target = by_base[base][0]
            for row, value in members:
                if value != target:
                    changes[row] = target
    return changes


def apply_company_groups(cleaned, original, changes, settings):
    """company_group: true. Every row of the same company gets the most common spelling of its name."""
    cleaned, updates = cleaned.copy(), []
    for column, spec in settings["columns"].items():
        if not spec.get("company_group") or column not in cleaned.columns:
            continue
        for row, new in consolidate(cleaned[column].to_dict()).items():
            updates.append((row, column, new, "company name written like the other rows of the same company"))
            cleaned.at[row, column] = new
    return cleaned, merge_changes(changes, updates, original)
