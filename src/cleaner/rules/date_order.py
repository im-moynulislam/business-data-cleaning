"""Deciding whether 03/04/2025 is the 3rd of April or the 4th of March, column by column."""

import copy

from cleaner.rules.dates import date_format_list, detect_date_order
from cleaner.rules.numbers import BANGLA_DIGITS


def resolve_date_orders(df, settings):
    """Return (settings, notes). Columns with "date_order" get their list of date formats here:
    dmy / mdy are as written, auto looks at the dates in the column."""
    wanted = [c for c, s in settings["columns"].items()
              if s.get("date_order") and c in df.columns and s.get("type") == "date" and not s.get("date_formats")]
    if not wanted:
        return settings, []
    settings, notes = copy.deepcopy(settings), []
    for column in wanted:
        spec = settings["columns"][column]
        choice = spec["date_order"]
        if choice == "auto":
            values = [v.translate(BANGLA_DIGITS) for v in df[column]]
            choice, ambiguous, (day_first, month_first) = detect_date_order(values)
            if choice == "mixed":
                notes.append(f"Column '{column}' has dates written both day-first ({day_first}) and month-first "
                             f"({month_first}). Each date was read the way that is possible; {ambiguous} that could be "
                             "either were read day first. Please check them.")
            elif ambiguous and not (day_first or month_first):
                notes.append(f"Column '{column}': {ambiguous} dates such as 03/04/2025 could be day-first or month-first and "
                             "nothing in the column decides. They were read day first. Ask the client, or set date_order.")
            elif month_first:
                notes.append(f"Column '{column}': dates are month first (MM/DD/YYYY) - found {month_first} that can only be read that way.")
        spec["date_formats"] = date_format_list(choice)
    return settings, notes
