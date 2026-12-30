"""Phone numbers from any country, written in the international form (E.164): +14155552671."""

import re
from functools import lru_cache

from cleaner.errors import CleanerError
from cleaner.rules.phone import split_phone_list

try:
    import phonenumbers
except ImportError:  # the package is listed in requirements.txt
    phonenumbers = None

FORMATS = ("e164", "international")
_EXT_SAFE_SEMI = re.compile(r";(?!ext=)", re.IGNORECASE)
# '418 629-5363, poste 201': the number, then a French or English word for extension and 1 to 6 digits.
_EXTENSION = re.compile(r"(?P<main>.*?\d)\s*,?\s*(?<![^\W\d_])(?:poste|post\.|extension|ext\.|ext|x|#|p\.)\s*(?P<ext>\d{1,6})",
                        re.IGNORECASE)


def _need_library():
    if phonenumbers is None:
        raise CleanerError('Phone numbers of "intl" type need the phonenumbers package: pip install phonenumbers')


def _format_one_phone(value, country="", style="e164"):
    """Return (formatted_value, is_valid) for a single phone number."""
    text = value.strip()
    if re.search(r"\d[eE][+-]?\d", text):  # Excel turned it into 1.4155E+10: the digits are gone
        return value, False
    found = _EXTENSION.fullmatch(text)
    if found:  # the number in front must be complete and valid by itself, otherwise nothing changes
        main, valid = _format_one_phone(found["main"], country, style)
        if not valid or ";ext=" in main:
            return value, False
        return f"{main};ext={found['ext']}", True
    if text.count(".") > 1:  # +90.212.349.96.00
        text = text.replace(".", " ")
    else:
        text = re.sub(r"(?<=\d)\.0+$", "", text)
    if text.startswith("00"):
        text = "+" + text[2:]
    try:
        number = phonenumbers.parse(text, country or None)
    except phonenumbers.NumberParseException:
        return value, False
    if not phonenumbers.is_valid_number(number):
        return value, False
    if style == "international":
        out = phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.INTERNATIONAL)
        return (out.replace(" ext. ", ";ext=") if number.extension else out), True
    out = phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
    return out + (f";ext={number.extension}" if number.extension else ""), True


@lru_cache(maxsize=65536)
def format_phone(value, country="", style="e164"):
    """Return the number written in the international form, or the value itself if it is not a valid number.
    country (ISO2 such as "US") is used for numbers written without a country code.
    An extension ("ext. 12", "x12") is kept: +14155552671;ext=12.
    Multiple valid numbers separated by / , ; | or 'or' are joined with ';'.
    If any part is invalid, the original value is returned unchanged."""
    _need_library()
    parts = split_phone_list(value)
    if parts is not None:
        results = [_format_one_phone(p, country, style) for p in parts]
        return ";".join(r[0] for r in results) if all(r[1] for r in results) else value
    return _format_one_phone(value, country, style)[0]


def _is_valid_one_phone(value):
    base = value.split(";ext=")[0]
    if not base.startswith("+"):
        return False
    try:
        return phonenumbers.is_valid_number(phonenumbers.parse(base, None))
    except phonenumbers.NumberParseException:
        return False


@lru_cache(maxsize=65536)
def is_valid_phone(value):
    """True for a number (or ';'-separated list of numbers) written with its country code (+...), valid for its country."""
    _need_library()
    parts = _EXT_SAFE_SEMI.split(value)
    if len(parts) > 1:
        return all(p and _is_valid_one_phone(p) for p in parts)
    return _is_valid_one_phone(value)


def phone_region(value):
    """The ISO2 country of a number written with its country code, or ''."""
    _need_library()
    try:
        return phonenumbers.region_code_for_number(phonenumbers.parse(value.split(";ext=")[0], None)) or ""
    except phonenumbers.NumberParseException:
        return ""
