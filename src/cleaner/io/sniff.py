"""Finding out how a text file is written: its encoding and its separator."""

import csv
import io

from cleaner.errors import CleanerError

DELIMITERS = [",", ";", "\t", "|"]
DELIMITER_NAMES = {",": "comma", ";": "semicolon", "\t": "tab", "|": "pipe"}


def decode_bytes(raw, encoding="auto"):
    """Return (text, encoding used, note or None)."""
    if encoding and encoding != "auto":
        try:
            return raw.decode(encoding), encoding, None
        except (UnicodeDecodeError, LookupError) as error:
            raise CleanerError(f"The file could not be read as {encoding} ({error}).")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8"), "utf-8-sig", None
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16"), "utf-16", "The file is UTF-16 (Excel's \"Unicode Text\"). It was read correctly."
        except UnicodeDecodeError:
            pass
    # UTF-16 without a byte-order mark: many zero bytes in a regular pattern
    if len(raw) >= 4 and raw[1:40:2].count(0) >= 0.3 * len(raw[1:40:2]) and raw[0:40:2].count(0) == 0:
        try:
            return raw.decode("utf-16-le"), "utf-16-le", "The file is UTF-16. It was read correctly."
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("utf-8"), "utf-8", None
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp1252"), "cp1252", "The file is not UTF-8. Read it as Windows-1252; check special characters."
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1", "The file is not UTF-8 or Windows-1252. Read it as Latin-1; check special characters."


def _field_counts(lines, delimiter):
    counts = []
    reader = csv.reader(lines, delimiter=delimiter)
    try:
        for values in reader:
            if values:
                counts.append(len(values))
    except csv.Error as error:
        if "field larger than field limit" in str(error).lower():
            raise CleanerError(
                f"The CSV is broken near line {reader.line_num}: a cell is longer than {csv.field_size_limit()} characters."
            )
        raise CleanerError(f"The CSV is broken near line {reader.line_num}: {error}")
    return counts


def sniff_delimiter(text, choice="auto", suffix=""):
    """Pick the separator. A comma is kept whenever the header really has commas,
    so the files that worked before are read exactly as before."""
    if choice and choice != "auto":
        names = {v: k for k, v in DELIMITER_NAMES.items()}
        return names.get(choice, choice if len(choice) == 1 else ",")
    lines = [line for line in io.StringIO(text, newline="").read().splitlines()[:60] if line.strip()]
    if not lines:
        return ","
    if suffix == ".tsv" and "\t" in lines[0]:
        return "\t"
    scores = {}
    for delimiter in DELIMITERS:
        counts = _field_counts(lines, delimiter)
        if not counts:
            continue
        usual = max(set(counts), key=lambda c: (counts.count(c), c))
        agree = counts.count(usual) / len(counts)
        if usual >= 2 and agree >= 0.7:
            scores[delimiter] = usual * agree
    if not scores:
        return ","
    best = max(scores, key=scores.get)
    # a comma wins unless another separator is clearly the real one
    return "," if "," in scores and scores[","] >= 0.8 * scores[best] else best


