"""Bangladeshi mobile numbers."""

import re


BD_PHONE = re.compile(r"01[3-9]\d{8}")
PHONE_LIST_SEP = re.compile(r"\s*(?:[,/|]|;(?!\s*ext\s*=))\s*|\s+or\s+", re.IGNORECASE)
MIN_PHONE_DIGITS = 7


def split_phone_list(value):
    """Split a cell holding 2+ phone numbers separated by / , ; | or 'or'.
    Keeps extensions (';ext=...') and single numbers with '/' (e.g. '030 / 1234567') together.
    Returns a list of parts when there are 2+ parts and every part has enough digits, else None."""
    parts = [p.strip() for p in PHONE_LIST_SEP.split(str(value).strip()) if p.strip()]
    if len(parts) < 2:
        return None
    if all(len(re.sub(r"\D", "", p)) >= MIN_PHONE_DIGITS for p in parts):
        return parts
    return None


def looks_like_several(value):
    """True if the cell seems to hold more than one number, so separators must not be removed.
    A "/" after a short area code (030 / 1234567) is still one number."""
    if re.search(r"[,;|]|\bor\b", value, re.IGNORECASE):
        return True
    return "/" in value and len(re.sub(r"\D", "", value.split("/")[0])) >= MIN_PHONE_DIGITS


def _bd_phone_one(value):
    """Clean one Bangladeshi mobile number -> 01XXXXXXXXX, or return value unchanged."""
    text = value.strip()
    if re.search(r"\d[eE][+-]?\d", text):
        return value
    text = re.sub(r"(?<=\d)\.0+$", "", text)
    digits = re.sub(r"[\s()./-]", "", text).lstrip("+")
    if not digits.isdigit():
        return value
    for code in ("00880", "880"):
        if digits.startswith(code) and len(digits) - len(code) == 10:
            digits = "0" + digits[len(code):]
            break
    if len(digits) == 10 and digits[0] == "1":
        digits = "0" + digits
    return digits if BD_PHONE.fullmatch(digits) else value


def bd_phone(value):
    """Bangladeshi mobile number -> 01XXXXXXXXX.
    +8801712345678, 8801712345678, 1712345678, 01712-345678, 01712345678.0 are all fixed.
    Multiple valid numbers separated by / , ; | or 'or' are joined with ';'.
    If any part is invalid, the original value is returned unchanged."""
    parts = split_phone_list(value)
    if parts is not None:
        cleaned = [_bd_phone_one(p) for p in parts]
        return ";".join(cleaned) if all(BD_PHONE.fullmatch(c) for c in cleaned) else value
    return _bd_phone_one(value)
