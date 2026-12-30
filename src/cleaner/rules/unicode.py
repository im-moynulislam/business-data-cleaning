"""Hidden and look-alike characters that copy-paste and web forms leave in cells."""

import unicodedata

import re

# Zero-width space, word joiner, byte-order mark, soft hyphen. The zero-width joiners
# U+200C and U+200D are kept: Bangla and Persian words need them.
HIDDEN = re.compile("[\u200b\u2060\ufeff\u00ad\u200e\u200f]")
TRANSLATE = {
    0x2018: "'", 0x2019: "'", 0x201A: "'", 0x201B: "'", 0x201C: '"', 0x201D: '"', 0x201E: '"',
    0x2013: "-", 0x2014: "-", 0x2212: "-", 0x2010: "-", 0x2011: "-",
    0x3000: " ", 0x00A0: " ", 0x2007: " ", 0x202F: " ", 0x2009: " ", 0x200A: " ", 0x2002: " ", 0x2003: " ",
    0x2026: "...",
}
TRANSLATE.update({code: chr(code - 0xFEE0) for code in range(0xFF01, 0xFF5F)})  # full-width ASCII
ODD = re.compile("[\u200b\u2060\ufeff\u00ad\u200e\u200f\u2018-\u201f\u2013\u2014\u2212\u2010\u2011\u3000"
                 "\u00a0\u2007\u202f\u2009\u200a\u2002\u2003\u2026\uff01-\uff5e\x00-\x08\x0b\x0c\x0e-\x1f]")


def tidy_unicode(text):
    """Invisible characters are removed, smart quotes and dashes become plain ones,
    full-width letters and digits become normal ones, other spaces become a space."""
    if not ODD.search(text):
        return text
    text = HIDDEN.sub("", text).translate(TRANSLATE)
    return re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)


def keeps_meaning(text, i):
    """True if the punctuation or symbol at text[i] changes what the word means:
    C#, C++, A+, B-, -5, .NET, %, currency and maths signs. A phone number's + does not."""
    ch = text[i]
    before = text[i - 1] if i else " "
    rest = text[i + 1:]
    after = rest[:1] or " "
    if ch == "#":
        return not before.isspace()
    if ch == "+":
        starts_number = (before.isspace() or before == "(") and rest.lstrip()[:1].isdigit()
        return not starts_number
    if ch == "-":
        return (before.isalpha() and after.isspace()) or (before.isspace() and after.isdigit())
    if ch == ".":
        return before.isspace() and after.isalpha()
    return ch == "%" or unicodedata.category(ch) in ("Sc", "Sm")


def marked_parts(text):
    """Every letter that carries a vowel sign or accent, and every symbol, in order.
    Two words whose lists differ are different words, however alike they look."""
    parts = []
    for ch in unicodedata.normalize("NFD", text):
        if unicodedata.category(ch)[0] == "M" and parts:
            parts[-1] += ch
        else:
            parts.append(ch)
    return [p for p in parts if len(p) > 1 or not (p.isalnum() or p.isspace())]


def words_only(text):
    """Punctuation becomes a space. Vowel signs (Bangla, Hindi ...) and meaningful symbols stay."""
    text = unicodedata.normalize("NFC", text)
    return "".join(ch if ch.isalnum() or ch.isspace() or unicodedata.category(ch)[0] == "M" or keeps_meaning(text, i)
                   else " " for i, ch in enumerate(text) if unicodedata.category(ch) != "Cf")  # Cf: invisible joiners
