"""Person names written in capitals the way names are really written, in many languages."""

import re

PARTICLES = {"van", "von", "der", "den", "de", "del", "della", "di", "da", "dos", "das", "du", "la", "le", "bin", "ibn",
             "al", "el", "ter", "ten", "af", "zu", "y", "e", "het", "te", "do", "ben", "bint", "st"}
TITLES = {"dr": "Dr", "mr": "Mr", "mrs": "Mrs", "ms": "Ms", "miss": "Miss", "prof": "Prof", "sr": "Sr", "jr": "Jr",
          "md": "Md", "sir": "Sir", "mx": "Mx"}
ROMAN = {"ii", "iii", "iv", "vi", "vii", "viii", "ix"}


def _word(word, first):
    low = word.lower()
    bare = low.strip(".")
    if bare in TITLES:
        return TITLES[bare]
    if bare in ROMAN:
        return word.upper()
    if not first and bare in PARTICLES:
        return low
    if re.fullmatch(r"(?:[a-z]\.)+", low):  # initials: j.r.
        return low.upper()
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
