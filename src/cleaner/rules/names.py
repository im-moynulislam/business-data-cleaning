"""Person names written in capitals the way names are really written, in many languages."""

import re

PARTICLES = {"van", "von", "der", "den", "de", "del", "della", "di", "da", "dos", "das", "du", "la", "le", "bin", "ibn",
             "al", "el", "ter", "ten", "af", "zu", "y", "e", "het", "te", "do", "ben", "bint", "st"}
TITLES = {"dr": "Dr", "mr": "Mr", "mrs": "Mrs", "ms": "Ms", "miss": "Miss", "prof": "Prof", "sr": "Sr", "jr": "Jr",
          "md": "Md", "sir": "Sir", "mx": "Mx"}
ROMAN = {"ii", "iii", "iv", "vi", "vii", "viii", "ix"}


def _word(word, first):
    if re.search(r"[,;](?=.)", word):  # 'BEGUM,MOSAMMAT': each side of the comma is its own name
        return "".join(p if p in ",;" else _word(p, True) for p in re.split(r"([,;])", word) if p)
    low = word.lower()
    bare = low.strip(".")
    if bare in TITLES:
        return TITLES[bare]
    if bare in ROMAN:
        return word.upper()
    if not first and bare in PARTICLES:
        return low
    initials = re.fullmatch(r"(\(?)((?:[a-z]\.)+)(\)?(?:'s)?[,;]?)", low)  # j.r.  (j.c.)  j.c.'s
    if initials:
        return initials[1] + initials[2].upper() + initials[3]
    out = []
    for piece in re.split(r"(-)", low):
        if piece == "-":
            out.append(piece)
            continue
        part = re.sub(r"(^|')([^\W\d_])", lambda m: m.group(1) + m.group(2).upper(), piece)
        if re.match(r"Mc[a-z]{2,}", part):
            part = "Mc" + part[2].upper() + part[3:]
        out.append(part)
    return "".join(out)


def name_case(value):
    """'JOHN o'NEIL' -> "John O'Neil", 'ludwig VAN beethoven' -> 'Ludwig van Beethoven'.
    A name that already mixes capital and small letters is trusted and only its spaces are tidied.
    Scripts without capital letters (Chinese, Arabic, Bangla ...) are never changed."""
    text = " ".join(value.split())
    letters = [c for c in text if c.isalpha()]
    if not letters or text == text.casefold() and text == text.upper():
        return text
    if not (text == text.upper() or text == text.lower()):
        return text
    return " ".join(_word(w, i == 0) for i, w in enumerate(text.split()))


TITLE_ACRONYMS = {"CEO", "CFO", "COO", "CTO", "CIO", "CMO", "CISO", "CPO", "CRO", "VP", "SVP", "EVP", "AVP", "HR", "IT", "QA", "PR",
                  "UX", "UI", "AI", "BD", "SEO", "SEM", "R&D", "PMO", "ERP", "CRM", "SaaS", "B2B", "B2C", "EMEA", "APAC", "LATAM",
                  "US", "UK", "EU", "II", "III", "IV"}
TITLE_SMALL = {"of", "and", "the", "for", "in", "at", "to", "a", "an", "&", "de", "et", "und"}


def job_title_case(value):
    """'HEAD OF IT' -> 'Head of IT', 'vp of sales' -> 'VP of Sales'. A title that already mixes capital and small letters is
    trusted and only its spaces are tidied."""
    text = " ".join(value.split())
    if not any(c.isalpha() for c in text) or not (text == text.upper() or text == text.lower()):
        return text
    known = {a.upper(): a for a in TITLE_ACRONYMS}

    def word(w, first):
        bare = w.upper().strip("(),.")
        if bare in known:
            return w.upper().replace(bare, known[bare])
        if not first and w.lower() in TITLE_SMALL:
            return w.lower()
        return re.sub(r"(^|[-/(])([^\W\d_])", lambda m: m.group(1) + m.group(2).upper(), w.lower())
    return " ".join(word(w, i == 0) for i, w in enumerate(text.split()))


HONORIFIC = re.compile(r"^(?:mr|mrs|ms|miss|mx|dr|prof|sir|madam|herr|frau|sra|mme|mlle)\.?\s+(?=\S)", re.I)


def strip_honorific(value):
    """'Ms. Bryan' -> 'Bryan', 'DR NEDDA' -> 'NEDDA'. Only a title at the very start, followed by another word."""
    return HONORIFIC.sub("", value.strip(), count=1)


SUFFIXES = {
    "jr", "sr", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x",
    "phd", "md", "do", "dds", "dvm", "jd", "esq", "mba", "msc", "bsc", "ba", "ma", "cpa", "rn",
}


def _is_suffix(text):
    words = [w.strip(".").lower() for w in text.split() if w.strip(".")]
    return bool(words) and all(w in SUFFIXES for w in words)


def split_person_name(value):
    """Return (first, last) without commas for a person name, or None when unsure.
    'Smith, John' -> ('John', 'Smith'); 'John Smith, PhD' -> ('John', 'Smith');
    'Sukarno' -> ('Sukarno', ''); 'Smith, Jr.' -> None."""
    text = " ".join(str(value).split())
    if not text:
        return ("", "")
    if "," in text:
        parts = [p.strip() for p in text.split(",")]
        if len(parts) == 2:
            left, right = parts
            if not left or not right:
                return None
            if _is_suffix(right):
                left_words = left.split()
                return (left_words[0], left_words[-1]) if len(left_words) >= 2 else None
            return (right, left)
        if len(parts) == 3 and _is_suffix(parts[2]) and parts[0] and parts[1] and not _is_suffix(parts[1]):
            return (parts[1], parts[0])
        return None
    words = text.split()
    if len(words) == 1:
        return (words[0], "")
    return (words[0], words[-1])


NICKNAME_GROUPS = (
    ("bob", "bobby", "rob", "robbie", "robert"),
    ("bill", "billy", "will", "willie", "willy", "william"),
    ("jim", "jimmy", "jamie", "james"),
    ("jack", "john", "johnny", "jon"),
    ("mike", "mikey", "michael"),
    ("dave", "david"),
    ("dan", "danny", "daniel"),
    ("tom", "tommy", "thomas"),
    ("joe", "joey", "joseph"),
    ("ben", "benny", "benjamin"),
    ("sam", "sammy", "samuel", "samantha"),
    ("alex", "alexander", "alexandra"),
    ("chris", "christopher", "christine", "christina"),
    ("matt", "matthew"),
    ("nick", "nicholas"),
    ("steve", "steven", "stephen"),
    ("tony", "anthony"),
    ("dick", "rick", "ricky", "rich", "richard"),
    ("ted", "ed", "eddie", "edward", "theodore"),
    ("liz", "lizzy", "beth", "betty", "elizabeth"),
    ("kate", "katie", "kathy", "katherine", "catherine"),
    ("maggie", "meg", "peggy", "margaret"),
    ("sue", "suzie", "susan", "susanne"),
    ("pat", "patty", "patricia", "patrick"),
    ("jen", "jenny", "jennifer"),
)
NICKNAMES = {name: frozenset(group) for group in NICKNAME_GROUPS for name in group}


def is_nickname_match(name_a, name_b):
    """True if two full names share the same last name and their first names
    are known English nickname equivalents (different spellings)."""
    wa = str(name_a).casefold().split()
    wb = str(name_b).casefold().split()
    if len(wa) < 2 or len(wb) < 2 or wa[0] == wb[0] or wa[1:] != wb[1:]:
        return False
    group = NICKNAMES.get(wa[0])
    return bool(group and wb[0] in group)
