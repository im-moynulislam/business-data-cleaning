"""Turn change and reason texts into fixed categories, so no client value is shown."""

import re

MERGED_INTO_RE = re.compile(r"\bmerged into row\s+\d+\b", re.IGNORECASE)
QUOTED_RE = re.compile(r"""'[^']*'|"[^"]*"|`[^`]*`""")
DIGITS_RE = re.compile(r"\d+")
CUT_RE = re.compile(r"[:(]")
VALUE_PAIR_RE = re.compile(r""": ['"].*['"] vs ['"]""")

# Fixed allowlist: only these categories ever appear in the HTML; anything else is "other".
FIXED_CATEGORIES = (
    ("the rejected duplicate on row", "Possible refusal on a rejected duplicate"),
    ("merged into row", "Merged into another record"), ("merged rows", "Merged with duplicate rows"),
    ("the values differ", "Conflicting values across duplicates"),
    ("filled from the duplicate on row", "Filled from a duplicate row"),
    ("changed to the usual spelling", "Standardised spelling"),
    ("name written with proper capitals", "Name capitalisation tidied"),
    ("job title written with proper capitals", "Job title capitalisation tidied"),
    ("company name tidied", "Company name tidied"),
    ("phone number written in the international form", "Phone number formatted"),
    ("web address tidied", "Web address tidied"),
    ("date written as yyyy-mm-dd", "Date formatted (YYYY-MM-DD)"),
    ("country written in one standard way", "Country standardised"),
    ("state / province written in one standard way", "State or province standardised"),
    ("postal code written in the usual form", "Postal code formatted"),
    ("email written in lowercase", "Email lowercased"),
    ("extra spaces removed", "Extra spaces removed"), ("spaces removed", "Extra spaces removed"),
    ("number tidied", "Number formatted"), ("currency removed", "Currency symbol removed"),
    ("placeholder removed", "Placeholder cleared"), ("empty value cleared", "Placeholder cleared"),
    ("invalid phone", "Invalid phone number"), ("invalid email", "Invalid email address"),
    ("invalid country", "Invalid country"), ("invalid date", "Invalid date"),
    ("invalid number", "Invalid number"), ("invalid web", "Invalid web address"),
    ("invalid url", "Invalid web address"), ("invalid postal", "Invalid postal code"),
    ("disposable email", "Disposable email domain"), ("missing required", "Missing required value"),
    ("duplicate", "Duplicate record"), ("test record", "Test or placeholder record"),
    ("removed commas / currency symbol", "Commas or currency symbols removed"),
    ("trimmed spaces", "Extra spaces removed"), ("converted to lowercase", "Converted to lowercase"),
    ("removed unit text", "Unit words removed from numbers"), ("k written as", "Short number written in full"),
    ("excel date number", "Excel date number written as a date"),
    ("removed hidden", "Hidden characters removed"), ("title", "Title removed from name"),
    ("missing", "Missing value"), ("role-based email", "Shared mailbox email"),
    ("possible duplicate", "Possible duplicate"), ("negative", "Negative number"),
)


def categorise_text(raw):
    """Map an action or reason string to a fixed privacy-safe category or 'other'."""
    text = str(raw or "").strip()
    if not text:
        return ""
    if VALUE_PAIR_RE.search(text):  # "column: 'a' vs 'b' (row N)"
        return "Conflicting values across duplicates"
    head = QUOTED_RE.sub(" ", CUT_RE.split(text, maxsplit=1)[0])
    head = re.sub(r"\s+", " ", DIGITS_RE.sub(" ", head).casefold()).strip(" -.,;")
    for prefix, label in FIXED_CATEGORIES:
        if head == prefix or head.startswith(prefix):
            return label
    return "other"
