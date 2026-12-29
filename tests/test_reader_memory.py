"""The memory-saving read_csv_rows must give exactly what the old one gave."""

import csv
import io
from pathlib import Path

import pytest

from cleaner.errors import CleanerError
from cleaner.io.readers import add_note, read_csv_rows
from cleaner.io.sniff import DELIMITER_NAMES, decode_bytes, sniff_delimiter


def old_read_csv_rows(path, options=None, notes=None):
    """read_csv_rows as it was before, kept here to compare against."""
    options = options or {}
    path = Path(path)
    text, encoding, note = decode_bytes(path.read_bytes(), options.get("encoding", "auto"))
    if note:
        add_note(notes, note)
    delimiter = sniff_delimiter(text, options.get("delimiter", "auto"), path.suffix.lower())
    if delimiter != ",":
        add_note(notes, f"The columns are separated by a {DELIMITER_NAMES.get(delimiter, delimiter)}, not a comma. Read correctly.")
    rows = []
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        start = 1
        for values in reader:
            # Only truly blank lines are skipped. A row like ",,," is real and gets checked.
            if len(values) > 1 or (values and values[0].strip()):
                rows.append((start, values))
            start = reader.line_num + 1
    except csv.Error as error:
        raise CleanerError(f"The CSV is broken near line {reader.line_num}: {error}")
    return rows


def outcome(reader, path, options):
    notes = []
    try:
        return "rows", reader(path, options, notes), notes
    except (CleanerError, csv.Error) as error:  # csv.Error can come from the sniffer
        return type(error).__name__, str(error), notes


def check_same(tmp_path, raw, options=None, name="table.csv"):
    path = tmp_path / name
    path.write_bytes(raw)
    expected = outcome(old_read_csv_rows, path, options)
    assert outcome(read_csv_rows, path, options) == expected
    return expected


TABLE = "name,country,note\nJosé,US,yes\nরহিম,US,\nJosé,US,yes\n"
LONG = "".join(f"{n},Company {n % 7},\"line one\r\nline two {n}\",José রহিম 😀\r\n" for n in range(4000))

TEXTS = {
    "plain": TABLE,
    "crlf": TABLE.replace("\n", "\r\n"),
    "cr": TABLE.replace("\n", "\r"),
    "mixed_endings": "a,b\r\n1,2\r3,4\n5,6",
    "semicolon": TABLE.replace(",", ";"),
    "tab": TABLE.replace(",", "\t"),
    "pipe": TABLE.replace(",", "|"),
    "quoted_breaks": 'a,b\n"one\ntwo","x\r\ny"\n"p\rq","say ""hi"""\nlast,row\n',
    "blank_lines": "\n\na,b\n\n   \n1,2\n\t\n\n3,4\n\n",
    "empty_cells": "a,b,c,d\n,,,\n , , , \n1,,,\n",
    "uneven_rows": "a,b,c\n1\n1,2,3,4\n",
    "odd_characters": "a,b\n\u2028,\u2029\n\u0085,\x0b\x0c\x1c\nx,\ufeff\n\U0001F600,\u00a0\n",
    "nul": "a,b\n\x00,1\n",                   # Python 3.10 rejects NUL, newer versions read it
    "late_nul": "a,b\n" + "1,2\n" * 100 + "\x00,1\n",
    "huge_field": "a,b\n1," + "z" * 140000 + "\n",
    "one_column": "name\nx\n\ny\n",
    "no_last_newline": "a,b\n1,2",
    "only_newlines": "\n\r\n\r",
    "empty": "",
    "long_file": "id,company,text,name\r\n" + LONG,
    "long_semicolon": "a;b\n" + "x;y\n" * 40000,
    "long_first_lines": "a|b\n" + ("z" * 30000 + "|1\n") * 80,
}


@pytest.mark.parametrize("key", TEXTS)
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_same_rows_and_notes(tmp_path, key, encoding):
    check_same(tmp_path, TEXTS[key].encode(encoding))


@pytest.mark.parametrize("raw, options", [
    ("name,city\nJosé,Zürich\n“a”,€5\n".encode("cp1252"), None),
    (b"name,city\n\x81\xe9,x\n", None),                                  # falls back to Latin-1
    (TABLE.encode("utf-16-le"), None),                                   # no byte-order mark
    ("a,b\n1,2\n".encode("utf-16-le"), {"encoding": "utf-16"}),          # chosen, no byte-order mark
    (TABLE.encode("utf-8-sig"), {"encoding": "utf-8"}),                  # the mark stays in the text
    (b"a,b\n+2AA-,2\n", {"encoding": "utf-7"}),                          # a lone surrogate
    ("a,b\n" .encode() + b"\\udc80,2\n" * 5000, {"encoding": "unicode_escape"}),
    (b"a;b,c\n1;2,3\n", {"delimiter": "semicolon"}),
    (b"a^b\n1^2\n", {"delimiter": "^"}),
    (b"a,b\n1,2\n", {"encoding": "no-such-encoding"}),
    ("é".encode("cp1252"), {"encoding": "utf-8"}),
])
def test_same_with_other_encodings_and_options(tmp_path, raw, options):
    check_same(tmp_path, raw, options)


def test_same_for_a_tsv_file(tmp_path):
    check_same(tmp_path, b"a, b\tc, d\n1, 2\t3, 4\n", name="table.tsv")


@pytest.mark.parametrize("text", [
    'a,b\n1,2\n"open,3\n4,5\n',
    'a,b\n"x"y,2\n',
    "a,b\n" + "1,2\n" * 30000 + '"x"y,2\n',
])
def test_same_error_for_a_broken_file(tmp_path, text):
    kind, message, _ = check_same(tmp_path, text.encode("utf-8"))
    assert kind == "CleanerError"
    assert message.startswith("The CSV is broken near line")
