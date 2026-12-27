"""Reading dates and times written in many styles."""

import re
from datetime import date, datetime, timedelta


DATE_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
                "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y"]


TEXT_FORMATS = ["%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y",
                "%b %d %Y", "%d-%b-%y", "%d %b %y", "%Y%m%d"]
MDY_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%m-%d-%Y", "%m.%d.%Y", "%m/%d/%y", "%m-%d-%y"] + TEXT_FORMATS
DMY_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%y"] + TEXT_FORMATS

NUMERIC_DATE = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})(?:[ T,].*)?$")


def detect_date_order(values):
    """Look at the numeric dates of a column such as 03/04/2025 and decide which comes first.
    Returns (order, ambiguous, evidence): order is "dmy", "mdy" or "mixed";
    ambiguous counts dates that could be read both ways; evidence says how sure we are."""
    day_first = month_first = ambiguous = 0
    for value in values:
        match = NUMERIC_DATE.match(value.strip())
        if not match:
            continue
        a, b = int(match.group(1)), int(match.group(2))
        if a > 12 and b <= 12:
            day_first += 1
        elif b > 12 and a <= 12:
            month_first += 1
        elif a <= 12 and b <= 12 and a != b:
            ambiguous += 1
    if day_first and month_first:
        return "mixed", ambiguous, (day_first, month_first)
    if month_first:
        return "mdy", ambiguous, (day_first, month_first)
    return "dmy", ambiguous, (day_first, month_first)


def date_format_list(order):
    """The date formats to try, in the order given. "mixed": day first, then month first."""
    if order == "mdy":
        return list(MDY_FORMATS)
    if order == "mixed":
        return DMY_FORMATS + [f for f in MDY_FORMATS if f not in DMY_FORMATS]
    return list(DMY_FORMATS)


TIME_AT_END = re.compile(r"[ T](?:[01]?\d|2[0-3]):[0-5]\d(:[0-5]\d)?(\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?$")


TIME_24 = re.compile(r"[ T,]+([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?:\.\d+)?\s*(?:Z|[+-]\d{2}:?\d{2})?$")


TIME_12 = re.compile(r"[ T,]+(1[0-2]|0?[1-9]):([0-5]\d)(?::([0-5]\d))?\s*([AaPp])\.?[Mm]\.?$")


def split_time(text):
    """'14 Mar 2025, 6:22:10 PM' -> ('14 Mar 2025', (18, 22, 10)). No time -> (text, None)."""
    match = TIME_12.search(text)
    if match:
        hour = int(match.group(1)) % 12 + (12 if match.group(4).lower() == "p" else 0)
        return text[:match.start()].rstrip(", "), (hour, int(match.group(2)), int(match.group(3) or 0))
    match = TIME_24.search(text)
    if match:
        return text[:match.start()].rstrip(", "), (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))
    return text, None


def standard_date(value, formats=None, strip_time=False, keep_time=False):
    """Return the date as YYYY-MM-DD (day before month), or None if not sure.
    strip_time: a time of day after the date ("2024-07-13 14:08:02") is ignored.
    keep_time:  the time is kept: "2024-07-13 14:08:02". 12-hour times (6:22 PM) work too.
                A time of exactly 00:00:00 is dropped (the cell is just a date)."""
    text = re.sub(r"[ T]00:00(:00)?$", "", value)
    clock = None
    if keep_time:
        text, clock = split_time(text)
    elif strip_time:
        text = TIME_AT_END.sub("", text)
        text, _ = split_time(text)
    for pattern in (["%Y-%m-%d"] + list(formats)) if formats else DATE_FORMATS:
        try:
            result = datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
        if keep_time and clock and clock != (0, 0, 0):
            result += " %02d:%02d:%02d" % clock
        return result
    return None


def excel_serial_to_date(value, keep_time=False):
    """Excel stores dates as numbers: 45730 = 2025-03-14, 45730.765 = 2025-03-14 18:21:36."""
    if not re.fullmatch(r"\d{5}(\.\d+)?", value) or not 20000 <= float(value) <= 80000:
        return value
    number = float(value)
    days, seconds = int(number), round((number - int(number)) * 86400)
    if seconds >= 86400:
        days, seconds = days + 1, 0
    result = (date(1899, 12, 30) + timedelta(days=days)).isoformat()
    if keep_time and seconds:
        result += " %02d:%02d:%02d" % (seconds // 3600, seconds % 3600 // 60, seconds % 60)
    return result


def is_standard_date(value, keep_time=False):
    if keep_time and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", value):
        try:
            datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
            return True
        except ValueError:
            return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False
