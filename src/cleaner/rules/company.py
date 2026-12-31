"""Company names: one way to write the legal ending (Ltd, Inc, GmbH ...), tidy capitals, one spelling per company."""

import re
import unicodedata
from collections import Counter

from cleaner.rules.changes import merge_changes
from cleaner.rules.unicode import words_only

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
# Ordinary two-letter words. Any other two-letter word in an ALL CAPS name (AR, XO) stays in capitals.
TWO_LETTER_WORDS = {"of", "de", "du", "la", "le", "et", "to", "in", "on", "at", "by", "or", "an", "da", "di", "el", "al", "co"}
# Dotted initials: J.C. or A.B.C
INITIALS = re.compile(r"(?<![^\W\d_])(?:[^\W\d_]\.){2,}(?:[^\W\d_](?![^\W\d_]))?")
SMALL_WORDS = {"and", "of", "the", "for", "de", "du", "la", "le", "von", "van", "der", "&", "y", "e", "und", "et"}
ACRONYMS_UPPER = {"USA", "UK", "IT", "HR", "AI", "BMW", "IBM", "HP", "SAP", "GM", "UPS", "TV", "PR", "DNA", "KFC", "BBC", "AT&T"}


SHORT_AND = re.compile(r"[^\W_]{1,2}&[^\W_]+|[^\W_]+&[^\W_]{1,2}")


def _tokens(text):
    return text.replace("&", " & ").split()


def split_ending(text):
    """('Acme Industries', 'Inc') for 'ACME Industries, Inc.'. ending is '' when there is none.
    Only the comma directly before the ending is removed; other commas and semicolons stay."""
    cleaned = text.strip()
    head, comma, last = cleaned.rpartition(",")
    if comma and last[:1].strip() and _ending(last):  # 'Acme,Inc.' has no space to split on
        cleaned = f"{head}, {last}"
    words = cleaned.split()
    for size in range(min(MAX_WORDS + 1, len(words) - 1), 0, -1):
        tail = " ".join(words[-size:])
        found = "" if re.search(r"[,;]", tail) else _ending(tail)
        if found:
            name = " ".join(words[:-size]).strip()
            # 'BEGUM, S. A.' may be a person's initials, not the ending SA: leave it as written
            if name.endswith(",") and found != "Co" and len(re.sub(r"[.\s]", "", tail)) == 2:
                return cleaned, ""
            return (name[:-1].rstrip() if name.endswith(",") else name), found
    return cleaned, ""


def _ending(tail):
    """The usual spelling of a legal ending, or '' when the text is not one."""
    key = re.sub(r"[.\s]+", " ", tail.lower()).strip()
    compact = re.sub(r"[.\s]+", "", tail.lower())
    return ENDING_OF.get(key) or ENDING_OF.get(compact) or ""


def _mc(word):
    """Mcmillen -> McMillen in each part of a hyphenated word, the same rule person names use.
    "Mac" is never guessed (Machinery)."""
    return "-".join("Mc" + p[2].upper() + p[3:] if re.match(r"Mc[a-z]{2,}", p) else p for p in word.split("-"))


def _case_word(word, keep_caps):
    if any(c.isdigit() for c in word) or SHORT_AND.fullmatch(word.strip(".,;:()[]\"'")):
        return word  # 3M, 7-ELEVEN, AT&T: recasing or spacing would change the name
    if re.search(r"[,;](?=.)", word):  # 'BEGUM,MOSAMMAT': each side of the comma is its own word
        return "".join(_case_word(piece, keep_caps) for piece in re.split(r"([,;])", word))
    core = word.strip(".,;:()[]\"'")
    if core != word and core:  # case the word, put its punctuation back
        start = word.index(core)
        if not INITIALS.search(word):
            return word[:start] + _case_word(core, keep_caps) + word[start + len(core):]
    if INITIALS.search(word):
        if re.search(r"\.[^\W\d_]{2,}", word):
            return word  # 'J.C.MECHANICAL': unsure, left as written
        cased = word[:1].upper() + word[1:].lower()
        return INITIALS.sub(lambda m: m.group().upper(), cased)
    if len(word) == 2 and word.isalpha() and word.isupper() and word.lower() not in TWO_LETTER_WORDS:
        return word
    if word.upper() in keep_caps:
        return word.upper()
    if re.fullmatch(r"[^aeiouAEIOU\W\d_]{2,4}", word) and word.isupper() and word.lower() not in SMALL_WORDS:
        return word  # HP, SKF, BMW: no vowels, kept as written
    if "'" in word or "-" in word:
        # a capital after ' only before two letters: O'Brien, but Bob's
        return _mc(re.sub(r"(^|-|'(?=[^\W\d_]{2}))([^\W\d_])", lambda m: m.group(1) + m.group(2).upper(), word.lower()))
    return _mc(word[:1].upper() + word[1:].lower())


def company_name(value, keep_caps=(), drop_the=False):
    """Tidy a company name. A name that already mixes capital and small letters keeps its capitals."""
    keep = {w.upper() for w in keep_caps} | ACRONYMS_UPPER
    name, ending = split_ending(" ".join(value.split()))
    if drop_the and re.match(r"(?i)the\s+\S", name):
        name = name[4:].lstrip()
    # 'AT&T', 'M&S' are one word; 'SMITH&SONS' and 'A & B' are two
    name = " ".join(w if SHORT_AND.fullmatch(w) else re.sub(r"\s*&\s*", " & ", w) for w in name.split())
    name = " ".join(name.split())
    if name and (name == name.upper() or name == name.lower()):
        words = name.split()
        name = " ".join(w.lower() if (i and w.strip(",;").lower() in SMALL_WORDS) else _case_word(w, keep) for i, w in enumerate(words))
    return f"{name} {ending}".strip() if ending else name


def company_key(value):
    """What makes two spellings of a company the same company."""
    name, ending = split_ending(" ".join(re.sub(r"[,;]+", " ", value).split()))
    key = words_only(name.casefold().replace("&", " and "))
    # the legal ending is part of the identity: Apex Industries Pvt Ltd and Apex Industries GmbH are two companies
    return " ".join(w for w in key.split() if w not in ("the",)) + "|" + ending


def _spelling_key(value):
    """Spellings may replace each other only when words, legal ending and comma-separated parts all match.
    A leading "The" is not counted, as before."""
    name, ending = split_ending(" ".join(value.split()))
    name = re.sub(r"(?i)^the\s+(?=\S)", "", name)
    parts = []
    for part in re.split(r"[,;]", unicodedata.normalize("NFC", name)):
        # Only separators are ignored. Vowel signs (Bangla, Hindi ...) and symbols (C#, C++) are part of the name.
        words = re.sub(r"""[.'"()\[\]/:-]""", " ", part.casefold()).replace("&", " and ")
        parts.append(" ".join(words.split()))
    return tuple(parts), ending


def consolidate(values):
    """{row: spelling} for the rows whose spelling differs from the most common spelling of the same company.
    A name is never given a legal ending, a word or a comma it did not have."""
    groups = {}
    for row, value in values.items():
        if value:
            groups.setdefault(_spelling_key(value), []).append((row, value))
    changes = {}
    for members in groups.values():
        counts = Counter(v for _, v in members)
        best = max(counts, key=lambda v: (counts[v], v == company_name(v), -len(v)))
        for row, value in members:
            if value != best:
                changes[row] = best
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
