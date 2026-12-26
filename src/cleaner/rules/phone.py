"""Bangladeshi mobile numbers."""

import re


BD_PHONE = re.compile(r"01[3-9]\d{8}")


def bd_phone(value):
    """Bangladeshi mobile number -> 01XXXXXXXXX.
    +8801712345678, 8801712345678, 1712345678, 01712-345678, 01712345678.0 are all fixed.
    A number Excel turned into 1.71235E+09 lost its digits and is left alone."""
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
