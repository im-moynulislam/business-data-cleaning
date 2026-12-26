"""Order and SKU numbers with a fixed prefix."""

import re


def format_id(value, fmt):
    """ORD-000123 style: '#123', 'ord-123', 'ORD123' -> 'ORD-000123'. Not sure -> left alone."""
    prefix, width = fmt["prefix"], fmt["digits"]
    core = re.escape(prefix.rstrip("-_ ")) if prefix.rstrip("-_ ") else ""
    match = re.fullmatch(rf"(?i)[#\s]*(?:{core})?[\s_-]*(\d+)", value.strip()) if core else \
        re.fullmatch(r"[#\s]*(\d+)", value.strip())
    if not match or len(match.group(1)) > width:
        return value
    return prefix + match.group(1).zfill(width)


def id_regex(fmt):
    return re.compile(re.escape(fmt["prefix"]) + r"\d{%d}" % fmt["digits"])
