"""Turn change and reason texts into fixed categories, so no client value is shown."""

import re
import unicodedata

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
    ("trimmed spaces", "Extra spaces removed"), ("repeated spaces", "Extra spaces removed"), ("converted to lowercase", "Converted to lowercase"), ("converted to uppercase", "Converted to uppercase"),
    ("removed unit text", "Unit words removed from numbers"), ("k written as", "Short number written in full"),
    ("excel date number", "Excel date number written as a date"),
    ("removed hidden", "Hidden characters removed"), ("title", "Title removed from name"),
    ("missing", "Missing value"), ("role-based email", "Shared mailbox email"),
    ("possible duplicate", "Possible duplicate"), ("negative", "Negative number"),
    ("null-like value", "Placeholder cleared"), ("standardised capitalisation", "Capitals and spaces tidied"),
    ("phone number written", "Phone number formatted"), ("id written in the usual form", "ID formatted"),
    ("bangla digits", "Bangla digits converted"), ("number written in words", "Number words written as digits"),
    ("replaced using client", "Replaced using your rule"), ("removed phone separators", "Phone number formatted"),
    ("empty value replaced by the default", "Default value filled in"),
    ("kept from the duplicate", "Kept from a duplicate row"), ("email domain corrected", "Email domain corrected"),
    ("percent turned into an amount", "Percent turned into an amount"),
    ("company name written like", "Company name made consistent"),
    ("code filled in", "Filled from your reference list"), ("code written as in", "Matched to your reference list"),
    ("empty value filled in from the reference", "Filled from your reference list"),
    ("sku identified", "Product code identified"), ("product name changed", "Product name made consistent"),
    ("possible email typo", "Possible email typo"), ("not merged automatically", "Kept apart for a person to check"),
    ("extra email kept", "Extra email address kept"), ("multiple phone numbers", "Several phone numbers separated"),
    ("multiple email addresses", "Several email addresses separated"), ("country not recognised", "Country not recognised"),
    ("row has the same email address", "Possible refusal on the same email address"),
    ("invalid", "Invalid value"),  # after the more exact "invalid ..." lines
)


PHONE_WORDS = {"phone", "telephone", "tel", "mobile", "cell", "telecopieur", "fax",
               "cellphone", "homephone", "workphone", "mobilephone"}
EMAIL_WORDS = {"email", "emails", "courriel"}
# Words that may follow without changing what the column holds: 'Phone Number', 'mobile_work', 'email address'.
FILLER_WORDS = {"number", "no", "num", "address", "work", "home", "office"}


def _column_words(column):
    """'ContactPhone2' -> ['contact', 'phone'], 'Télécopieur1' -> ['telecopieur']."""
    text = unicodedata.normalize("NFKD", str(column))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text).casefold()
    words = re.findall(r"[^\W\d_]+", text)
    while words and words[-1] in FILLER_WORDS:
        words.pop()
    return words


def is_phone_column(column):
    words = _column_words(column)
    return bool(words) and words[-1] in PHONE_WORDS


def is_email_column(column):
    words = _column_words(column)
    return bool(words) and (words[-1] in EMAIL_WORDS or words[-2:] in (["e", "mail"],))


def shown_names(columns):
    """{column: name that is safe to show}. A file without a header row has client values where the
    names should be; then only positions are shown."""
    names = [str(c) for c in columns if not str(c).startswith("_")]
    headerless = any(re.search(r"[^@\s]+@[^@\s]+\.[^@\s]+", n) or len(re.sub(r"\D", "", n)) >= 7 for n in names)
    return {n: f"column {i}" if headerless else n for i, n in enumerate(names, 1)}


def categorise_text(raw):
    """Map an action or reason string to a fixed privacy-safe category or 'other'."""
    text = str(raw or "").strip()
    if not text:
        return ""
    if VALUE_PAIR_RE.search(text):  # "column: 'a' vs 'b' (row N)"
        return "Conflicting values across duplicates"
    if text.casefold() == "removed .0":
        return "Trailing .0 removed"
    head = QUOTED_RE.sub(" ", CUT_RE.split(text, maxsplit=1)[0])
    head = re.sub(r"\s+", " ", DIGITS_RE.sub(" ", head).casefold()).strip(" -.,;")
    if head.startswith("invalid "):  # "Invalid <column name>": the name says what kind of value it is
        column = CUT_RE.split(text, maxsplit=1)[0][len("invalid "):]
        if is_phone_column(column):
            return "Invalid phone number"
        if is_email_column(column):
            return "Invalid email address"
    for prefix, label in FIXED_CATEGORIES:
        if head == prefix or head.startswith(prefix):
            return label
    return "other"
