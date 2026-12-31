"""Salesforce-only rules for the export: checkbox values, state without country, --country.

Nothing here runs for HubSpot. Only column names, header names and counts are printed, never values.
"""

from cleaner.consent_terms import (BLOCKED, CONSENTED, NOT_BLOCKED, REFUSED, column_kind,
                                   value_key)
from cleaner.errors import CleanerError

# Salesforce checkbox fields: a cell must be TRUE or FALSE. TRUE means "do not contact this way".
CHECKBOX_HEADERS = ("email opt out", "do not call")
# State header -> the country header Salesforce needs beside it (compared in lower case).
STATE_COUNTRY = {
    "state/province": "Country",
    "mailing state/province": "Mailing Country",
    "billing state/province": "Billing Country",
    "shipping state/province": "Shipping Country",
    "other state/province": "Other Country",
}
DEFAULT_COUNTRY = {"contacts": "Mailing Country", "companies": "Billing Country"}
# Headers from a map made before contacts had Contact field names.
OLD_HEADERS = ("company", "street", "city", "state/province", "zip/postal code", "country")


def _low(header):
    return header.strip().casefold()


def disputed_columns(settings):
    """Columns whose "merge_wins" setting says the opposite of their name: direction unknown."""
    said = {"yes": "block", "no": "consent"}
    return {column for column, spec in settings.get("columns", {}).items()
            if spec.get("merge_wins") in said and column_kind(column) in ("block", "consent")
            and said[spec["merge_wins"]] != column_kind(column)}


def _checkbox_value(value, kind):
    """TRUE, FALSE, "" (empty stays empty) or None (unclear: never guessed)."""
    word = value_key(value)
    if not word:
        return ""
    true_words, false_words = (BLOCKED, NOT_BLOCKED) if kind == "block" else (REFUSED, CONSENTED)
    return "TRUE" if word in true_words else "FALSE" if word in false_words else None


class SalesforceRules:
    """The rules for one export. kept_pairs is [(our column, Salesforce header)]."""

    def __init__(self, kept_pairs, records, country=None, disputed=()):
        self.pairs = list(kept_pairs)
        self.country = country.strip() if country is not None else None
        if self.country == "":
            raise CleanerError("--country needs a country name, for example --country \"Canada\".")
        self.checkboxes = {}  # column -> (header, "block" or "consent")
        for column, header in self.pairs:
            if _low(header) not in CHECKBOX_HEADERS:
                continue
            kind = column_kind(column)
            if kind not in ("block", "consent") or column in disputed:
                raise CleanerError(
                    f"Cannot know the direction of column '{column}' (mapped to '{header}'): does 'yes' "
                    "mean 'may contact' or 'do not contact'? Nothing was exported. In the client settings, "
                    "put this header under \"aliases\" of a column named do_not_contact (yes = do not "
                    "contact) or subscribed (yes = may contact), remove a \"merge_wins\" that says the "
                    "opposite, then clean the file again.")
            self.checkboxes[column] = (header, kind)
        self.headers = [header for _, header in self.pairs]
        lower = [_low(h) for h in self.headers]
        self.states = {i: _low(STATE_COUNTRY[h]) for i, h in enumerate(lower) if h in STATE_COUNTRY}
        if self.country is not None:  # add the country column(s) the file does not have
            wanted = [STATE_COUNTRY[lower[i]] for i in self.states]
            if not wanted and not any(h.endswith("country") for h in lower):
                wanted = [DEFAULT_COUNTRY[records]]
            self.headers += [w for w in wanted if _low(w) not in lower]
        self.old_headers = records == "contacts" and any(_low(h) in OLD_HEADERS for h in self.headers)
        self.empty_checkbox = self.states_left_empty = self.countries_filled = 0

    def problem(self, row):
        """A skip reason when a checkbox value is unclear, else ''."""
        bad = [header for column, (header, kind) in self.checkboxes.items()
               if _checkbox_value(row.get(column, ""), kind) is None]
        return f"Unclear value for {', '.join(bad)}: check it" if bad else ""

    def values(self, row):
        """The output cells of one row that will be exported, in the order of self.headers."""
        out, empty = [], False
        for column, _ in self.pairs:
            value = row.get(column, "")
            if column in self.checkboxes:
                value = _checkbox_value(value, self.checkboxes[column][1])
                empty = empty or value == ""
            out.append(value)
        out += [""] * (len(self.headers) - len(out))
        countries = {_low(h): i for i, h in enumerate(self.headers) if _low(h).endswith("country")}
        if self.country is not None:
            blanks = [i for i in countries.values() if not out[i].strip()]
            for i in blanks:
                out[i] = self.country
            self.countries_filled += bool(blanks)
        lost = [i for i, partner in self.states.items()
                if out[i].strip() and not (partner in countries and out[countries[partner]].strip())]
        for i in lost:
            out[i] = ""
        self.states_left_empty += bool(lost)
        self.empty_checkbox += empty
        return out

    def report(self):
        return {"columns": [(c, h, k) for c, (h, k) in self.checkboxes.items()],
                "empty_checkbox": self.empty_checkbox, "states_left_empty": self.states_left_empty,
                "countries_filled": self.countries_filled, "country_given": self.country is not None,
                "old_headers": self.old_headers}


def print_salesforce(res):
    """Say how each checkbox column was read and what was changed (counts only)."""
    report = res.get("salesforce")
    if not report:
        return
    for column, header, kind in report["columns"]:
        rule = ("yes = do not contact, written TRUE" if kind == "block"
                else "yes = may contact, written FALSE; no is written TRUE")
        print(f"{column} -> {header}: read as a {kind} column ({rule})")
    if report["columns"]:
        print(f"Rows with an empty Email Opt Out / Do Not Call value: {report['empty_checkbox']}"
              + (" (Salesforce may show these as NOT opted out)" if report["empty_checkbox"] else ""))
    if report["states_left_empty"]:
        print(f"State left empty because the row has no country: {report['states_left_empty']} "
              "(the cleaned file keeps it). If you KNOW the country, use --country.")
    if report["country_given"]:
        print(f"Country filled with your --country value: {report['countries_filled']}")
    if report["old_headers"]:
        print("WARNING: your map still uses old names (such as Company or State/Province). "
              "Contacts use Account Name and the Mailing names: check the map.")
