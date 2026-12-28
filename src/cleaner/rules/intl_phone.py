"""Phone numbers from any country, written in the international form (E.164): +14155552671."""

import re
from functools import lru_cache

from cleaner.errors import CleanerError

try:
    import phonenumbers
except ImportError:  # the package is listed in requirements.txt
    phonenumbers = None

FORMATS = ("e164", "international")


def _need_library():
    if phonenumbers is None:
        raise CleanerError('Phone numbers of "intl" type need the phonenumbers package: pip install phonenumbers')


@lru_cache(maxsize=65536)
def format_phone(value, country="", style="e164"):
    """Return the number written in the international form, or the value itself if it is not a valid number.
    country (ISO2 such as "US") is used for numbers written without a country code.
    An extension ("ext. 12", "x12") is kept: +14155552671;ext=12."""
    _need_library()
    text = value.strip()
    if re.search(r"\d[eE][+-]?\d", text):  # Excel turned it into 1.4155E+10: the digits are gone
        return value
    if text.count(".") > 1:  # +90.212.349.96.00
        text = text.replace(".", " ")
    else:
        text = re.sub(r"(?<=\d)\.0+$", "", text)
    if text.startswith("00"):
        text = "+" + text[2:]
    try:
        number = phonenumbers.parse(text, country or None)
    except phonenumbers.NumberParseException:
        return value
    if not phonenumbers.is_valid_number(number):
        return value
    if style == "international":
        out = phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.INTERNATIONAL)
        return out.replace(" ext. ", ";ext=") if number.extension else out
    out = phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
    return out + (f";ext={number.extension}" if number.extension else "")


@lru_cache(maxsize=65536)
def is_valid_phone(value):
    """True for a number already written with its country code (+...), valid for its country."""
    _need_library()
    base = value.split(";ext=")[0]
    if not base.startswith("+"):
        return False
    try:
        return phonenumbers.is_valid_number(phonenumbers.parse(base, None))
    except phonenumbers.NumberParseException:
        return False


def phone_region(value):
    """The ISO2 country of a number written with its country code, or ''."""
    _need_library()
    try:
        return phonenumbers.region_code_for_number(phonenumbers.parse(value.split(";ext=")[0], None)) or ""
    except phonenumbers.NumberParseException:
        return ""
