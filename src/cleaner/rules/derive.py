"""New columns made from existing ones (the "derive" setting)."""

import re
from datetime import date

from cleaner.errors import CleanerError
from cleaner.rules.bd_places import NAMES
from cleaner.rules.names import split_person_name

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
DATE_PARTS = ["year", "month", "month_name", "day", "weekday", "quarter", "week"]
_NAME_PATTERN = re.compile("|".join(sorted((re.escape(n) for n in NAMES), key=len, reverse=True)), re.I)


def find_place(text):
    """(district, division) named in an address, '' when none. The last name in the text wins
    ("House 5, Dhaka Road, Cumilla" is Cumilla)."""
    best = None
    lowered = text.lower()
    for match in _NAME_PATTERN.finditer(lowered):
        before = lowered[match.start() - 1] if match.start() else " "
        after = lowered[match.end()] if match.end() < len(lowered) else " "
        if (before.isalpha() and before.isascii()) or (after.isalpha() and after.isascii() and match.group().isascii()):
            continue
        best = NAMES[match.group()]
    return best or ("", "")


def date_part(text, part):
    try:
        day = date.fromisoformat(text[:10])
    except ValueError:
        return ""
    return {"year": str(day.year), "month": f"{day.month:02d}", "month_name": MONTHS[day.month - 1],
            "day": f"{day.day:02d}", "weekday": WEEKDAYS[day.weekday()], "quarter": f"Q{(day.month - 1) // 3 + 1}",
            "week": f"{day.isocalendar()[1]:02d}"}[part]


def _pick_split(text, part, sep):
    """Pick one part of a split cell. For space-separated first/last splits (part 1 or -1),
    handle 'LAST, First', suffixes after a comma, and single names without duplicating."""
    if sep == " " and part in (1, -1):
        parsed = split_person_name(text)
        if parsed is None:
            return ""
        first, last = parsed
        return first if part == 1 else last
    pieces = [p.strip() for p in text.split(sep)] if text.strip() else []
    if sep == " ":
        pieces = text.split()
    index = part - 1 if part > 0 else part
    return pieces[index] if pieces and -len(pieces) <= index < len(pieces) else ""


def derive_columns(df, rules, notes=None):
    """Add the columns of the derive rules to df (a copy is returned).
    A rule whose source column is not in the file is skipped, and a note says so."""
    df = df.copy()
    in_file = set(df.columns)

    def put(name, values):
        """A derived column may fill empty cells, but never replaces a value from the file."""
        values = list(values)
        if name in in_file and any(old.strip() and old != new for old, new in zip(df[name], values)):
            raise CleanerError(f"derive would replace the values of the column '{name}', which the file already "
                               "has. Nothing was saved. In the client settings, give the derived column a new "
                               "name (or remove that derive rule).")
        df[name] = values

    for rule in rules:
        kind, source = rule["type"], rule.get("from")
        needed = source if isinstance(source, list) else [source]
        absent = [c for c in needed if c not in df.columns]
        if absent:
            if notes is not None:
                notes.append(f"derive: the column(s) {absent} are not in the file, so {derived_names([rule])} were not made.")
            continue
        if kind == "split":
            part, sep = int(rule.get("part", 1)), rule.get("separator", " ")
            put(rule["column"], df[source].map(lambda text, part=part, sep=sep: _pick_split(text, part, sep)))
        elif kind == "extract":
            pattern, group = re.compile(rule["pattern"]), int(rule.get("group", 0))

            def grab(text):
                found = pattern.search(text)
                return (found.group(group) or "") if found else ""
            put(rule["column"], df[source].map(grab))
        elif kind == "concat":
            sep = rule.get("separator", " ")
            put(rule["column"], [sep.join(v for v in values if v.strip())
                                 for values in zip(*(df[c] for c in source))])
        elif kind == "bd_location":
            places = df[source].map(find_place)
            put(rule.get("district", "district"), [p[0] for p in places])
            put(rule.get("division", "division"), [p[1] for p in places])
        elif kind == "date_parts":
            for part in rule["parts"]:
                put(f"{source}_{part}", df[source].map(lambda text, part=part: date_part(text, part)))
    return df


def derived_names(rules):
    names = []
    for rule in rules or []:
        if rule.get("type") == "bd_location":
            names += [rule.get("district", "district"), rule.get("division", "division")]
        elif rule.get("type") == "date_parts":
            names += [f"{rule['from']}_{p}" for p in rule.get("parts", [])]
        elif rule.get("column"):
            names.append(rule["column"])
    return names
