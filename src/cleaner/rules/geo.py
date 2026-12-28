"""Countries, states and postal codes, for addresses from anywhere in the world."""

import re
import unicodedata
from functools import lru_cache

from cleaner.rules.country_data import ISO2_ISO3, ISO2_NAME, NAMES

# The short names people use, instead of the formal ISO names.
NAME_OVERRIDES = {"RU": "Russia", "VN": "Vietnam", "IR": "Iran", "SY": "Syria", "TZ": "Tanzania", "BO": "Bolivia",
                  "VE": "Venezuela", "MD": "Moldova", "LA": "Laos", "CZ": "Czechia", "PS": "Palestine", "KP": "North Korea",
                  "TR": "Turkey", "BN": "Brunei", "CV": "Cape Verde", "FM": "Micronesia", "MK": "North Macedonia"}


def _fold(text):
    text = re.sub(r"[\s.]+", " ", text.strip().lower()).strip()
    return text


@lru_cache(maxsize=4096)
def to_iso2(value):
    """'Deutschland', 'germany', 'DEU', 'de' -> 'DE'. '' when the country is not recognised."""
    key = _fold(value)
    if key in NAMES:
        return NAMES[key]
    plain = unicodedata.normalize("NFKD", key).encode("ascii", "ignore").decode()
    if plain in NAMES:
        return NAMES[plain]
    dotless = key.replace(" ", "")
    return NAMES.get(dotless, "")


def country_name(iso2):
    return NAME_OVERRIDES.get(iso2) or ISO2_NAME.get(iso2, "")


def format_country(value, style="iso2"):
    """The country in the wanted style (iso2, iso3 or name). The value itself if it is not recognised."""
    code = to_iso2(value)
    if not code:
        return value
    return {"iso2": code, "iso3": ISO2_ISO3.get(code, code), "name": country_name(code)}[style]


def is_country(value, style="iso2"):
    code = to_iso2(value)
    return bool(code) and format_country(value, style) == value


# ------------------------------------------------------------------ states / provinces

US_STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
             "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
             "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
             "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
             "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
             "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
             "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
             "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
             "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
             "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming"}
CA_PROVINCES = {"AB": "Alberta", "BC": "British Columbia", "MB": "Manitoba", "NB": "New Brunswick",
                "NL": "Newfoundland and Labrador", "NS": "Nova Scotia", "NT": "Northwest Territories", "NU": "Nunavut",
                "ON": "Ontario", "PE": "Prince Edward Island", "QC": "Quebec", "SK": "Saskatchewan", "YT": "Yukon"}
AU_STATES = {"NSW": "New South Wales", "VIC": "Victoria", "QLD": "Queensland", "SA": "South Australia",
             "WA": "Western Australia", "TAS": "Tasmania", "ACT": "Australian Capital Territory",
             "NT": "Northern Territory"}
REGIONS = {"US": US_STATES, "CA": CA_PROVINCES, "AU": AU_STATES}
_BY_NAME = {}
for _country, _table in REGIONS.items():
    for _abbr, _name in _table.items():
        _BY_NAME.setdefault(_name.lower(), {})[_country] = _abbr
_BY_NAME["washington dc"] = {"US": "DC"}
_BY_NAME["washington d.c."] = {"US": "DC"}
_BY_NAME["québec"] = {"CA": "QC"}


def format_state(value, style="abbr", country=""):
    """'california' -> 'CA' (abbr) or 'CA' -> 'California' (name). Unknown values are left alone.
    country (ISO2) picks between the US, Canada and Australia; the US is assumed when it is unknown."""
    text = _fold(value)
    countries = [country] if country in REGIONS else ["US", "CA", "AU"]
    if style == "abbr":
        hit = _BY_NAME.get(text)
        if hit:
            for c in countries:
                if c in hit:
                    return hit[c]
        return value.upper() if value.upper() in {a for c in countries for a in REGIONS[c]} else value
    for c in countries:
        if value.upper() in REGIONS[c]:
            return REGIONS[c][value.upper()]
    return value


def is_state(value, country=""):
    countries = [country] if country in REGIONS else ["US", "CA", "AU"]
    return any(value in REGIONS[c] for c in countries)


# ------------------------------------------------------------------------ postal codes

POSTAL = {  # country: (pattern of the standard written form, digits to pad with zeros or 0)
    "US": (r"\d{5}(-\d{4})?", 5), "CA": (r"[A-Z]\d[A-Z] \d[A-Z]\d", 0), "GB": (r"[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}", 0),
    "DE": (r"\d{5}", 5), "FR": (r"\d{5}", 5), "ES": (r"\d{5}", 5), "IT": (r"\d{5}", 5), "NL": (r"\d{4} [A-Z]{2}", 0),
    "BE": (r"\d{4}", 4), "AT": (r"\d{4}", 4), "CH": (r"\d{4}", 4), "AU": (r"\d{4}", 4), "NZ": (r"\d{4}", 4),
    "IN": (r"\d{6}", 6), "BD": (r"\d{4}", 4), "PK": (r"\d{5}", 5), "LK": (r"\d{5}", 5), "JP": (r"\d{3}-\d{4}", 0),
    "BR": (r"\d{5}-\d{3}", 0), "MX": (r"\d{5}", 5), "AR": (r"[A-Z]?\d{4}([A-Z]{3})?", 0), "SE": (r"\d{3} \d{2}", 0),
    "NO": (r"\d{4}", 4), "DK": (r"\d{4}", 4), "FI": (r"\d{5}", 5), "PL": (r"\d{2}-\d{3}", 0), "PT": (r"\d{4}-\d{3}", 0),
    "IE": (r"[A-Z]\d{2} [A-Z\d]{4}|D6W [A-Z\d]{4}", 0), "ZA": (r"\d{4}", 4), "SG": (r"\d{6}", 6), "KR": (r"\d{5}", 5),
    "TR": (r"\d{5}", 5), "RU": (r"\d{6}", 6), "CN": (r"\d{6}", 6), "ID": (r"\d{5}", 5), "TH": (r"\d{5}", 5),
    "MY": (r"\d{5}", 5), "PH": (r"\d{4}", 4), "VN": (r"\d{6}", 6), "EG": (r"\d{5}", 5), "NG": (r"\d{6}", 6),
    "CZ": (r"\d{3} \d{2}", 0), "GR": (r"\d{3} \d{2}", 0), "RO": (r"\d{6}", 6), "HU": (r"\d{4}", 4), "IL": (r"\d{7}", 7),
}


def format_postal(value, country):
    """The postal code in its usual written form for that country. Unknown countries are left alone."""
    rule = POSTAL.get(country)
    if not rule:
        return value
    pattern, pad = rule
    text = re.sub(r"\s+", " ", value.strip().upper())
    if re.fullmatch(pattern, text):
        return text
    compact = re.sub(r"[\s-]", "", text)
    if country == "CA" and re.fullmatch(r"[A-Z]\d[A-Z]\d[A-Z]\d", compact):
        return compact[:3] + " " + compact[3:]
    if country == "GB" and re.fullmatch(r"[A-Z]{1,2}\d[A-Z\d]?\d[A-Z]{2}", compact):
        return compact[:-3] + " " + compact[-3:]
    if country == "NL" and re.fullmatch(r"\d{4}[A-Z]{2}", compact):
        return compact[:4] + " " + compact[4:]
    if country == "SE" and re.fullmatch(r"\d{5}", compact):
        return compact[:3] + " " + compact[3:]
    if country in ("CZ", "GR") and re.fullmatch(r"\d{5}", compact):
        return compact[:3] + " " + compact[3:]
    if country == "JP" and re.fullmatch(r"\d{7}", compact):
        return compact[:3] + "-" + compact[3:]
    if country == "BR" and re.fullmatch(r"\d{8}", compact):
        return compact[:5] + "-" + compact[5:]
    if country == "PL" and re.fullmatch(r"\d{5}", compact):
        return compact[:2] + "-" + compact[2:]
    if country == "PT" and re.fullmatch(r"\d{7}", compact):
        return compact[:4] + "-" + compact[4:]
    if country == "US" and compact.isdigit() and len(compact) == 8 and "-" in text:  # ZIP+4 that lost its leading zero
        compact = compact.zfill(9)
    if country == "US" and re.fullmatch(r"\d{9}", compact):
        return compact[:5] + "-" + compact[5:]
    if pad and compact.isdigit() and len(compact) < pad and "-" not in pattern and " " not in pattern:
        return compact.zfill(pad)  # Excel dropped the leading zero: 2134 -> 02134
    if country == "US" and compact.isdigit() and len(compact) == 4:
        return compact.zfill(5)
    return value


def is_postal(value, country):
    rule = POSTAL.get(country)
    return True if not rule else bool(re.fullmatch(rule[0], value))
