"""Reading numbers: commas, currency, words, k-suffix, Bangla digits, units."""

import re
from decimal import Decimal, ROUND_HALF_UP


# 1200 | 1,200 | 1,200.50 | 1,20,000 (lakh style), with an optional sign
GROUPED_NUMBER = re.compile(r"[+-]?(\d{1,3}(,\d{3})+|\d{1,2}(,\d{2})*,\d{3})(\.\d+)?")


SUFFIXED = re.compile(r"(?i)[+-]?\d+(\.\d+)?\s*(k|m|mn|mm|b|bn)")
SUFFIX_FACTOR = {"k": 1000, "m": 1000000, "mn": 1000000, "mm": 1000000, "b": 1000000000, "bn": 1000000000}


CURRENCY = re.compile(r"(?i)^([+-]?)\s*(?:৳|\$|€|£|₹|tk\.?|bdt|usd)\s*|\s*(?:৳|\$|€|£|₹|/-|tk\.?|bdt|usd)$")


def read_number_text(value):
    """'$1,200' -> '1200'. Anything it is not sure about is left alone."""
    text = CURRENCY.sub(lambda m: m.group(1) or "", value).strip()
    if GROUPED_NUMBER.fullmatch(text):
        text = text.replace(",", "")
    if text != value and re.fullmatch(r"[+-]?\d+(\.\d+)?", text):
        return text
    if text != value and SUFFIXED.fullmatch(text):  # $634k, 1.2M: the suffix is read next
        return text
    return value


BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


ONES = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split())}


TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}


def expand_k(value):
    """'1.25k' -> '1250', '$2M' is read as 2000000 (k, m, mn, mm, b, bn). Anything else is left alone."""
    match = SUFFIXED.fullmatch(value.strip())
    if not match:
        return value
    number = re.match(r"[+-]?\d+(?:\.\d+)?", value.strip()).group(0)
    return format((Decimal(number) * SUFFIX_FACTOR[match.group(2).lower()]).normalize(), "f")


def drop_zero_fraction(value):
    """'1250.0' -> '1250' (for whole numbers only)."""
    match = re.fullmatch(r"([+-]?\d+)\.0+", value)
    return match.group(1) if match else value


def number_from_words(value):
    """'two' -> '2', 'twenty-one' -> '21', 'two hundred fifty' -> '250'. Not sure -> the value is left alone."""
    words = [w for w in re.split(r"[\s-]+", value.strip().lower()) if w and w != "and"]
    if not words:
        return value
    total = current = 0
    for word in words:
        if word in ONES:
            current += ONES[word]
        elif word in TENS:
            current += TENS[word]
        elif word == "hundred":
            current = max(current, 1) * 100
        else:
            return value
    return str(total + current)


def strip_units(value, units):
    """'25 pcs' -> '25' (only when the rest is a plain number)."""
    words = "|".join(re.escape(u.strip()) for u in sorted(units, key=len, reverse=True))
    match = re.fullmatch(rf"(?i)([+-]?\d[\d,]*(?:\.\d+)?)\s*(?:{words})\.?", value)
    return match.group(1) if match else value


def round_half_up(number, places):
    return number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
