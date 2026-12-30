"""Words that differ by a vowel sign, accent or meaningful symbol are never the same word."""

import unicodedata

import pandas as pd
import pytest

from cleaner.checks.merge import _exact_name_key, _norm
from cleaner.merge_review import _compare_key
from cleaner.rules.company import company_key
from cleaner.rules.spelling import apply_canonical, closest_canonical_key, closest_key, spelling_key
from cleaner.settings.load import safe_client_name

# (one word, a different word)
DIFFERENT = [
    ("কাল", "কিল"),          # Bangla vowel signs
    ("বিকাল", "বিকেল"),       # long enough to look like a one-letter typo
    ("पानी", "पनी"),          # Hindi
    ("côte", "côté"),         # French accents
    ("cote", "côte"),
    ("Montreal", "Montréal"),
    ("C#", "C++"),
    ("C#", "C"),
    ("Developer C++", "Developer C#"),
    ("B-", "B+"),
    ("B-", "B"),
    (".NET", "NET"),
]


def _canonical(values, spec="auto"):
    table = pd.DataFrame({"v": values}, index=range(2, len(values) + 2))
    changes = pd.DataFrame(columns=["source_row", "record_id", "column", "old_value", "new_value", "action", "applied_to"])
    cleaned, _ = apply_canonical(table, table, changes, {"columns": {"v": {"canonical": spec}}})
    return list(cleaned["v"])


@pytest.mark.parametrize("common, rare", DIFFERENT)
def test_auto_keeps_different_words(common, rare):
    values = [common] * 10 + [rare] * 5
    assert _canonical(values) == values


@pytest.mark.parametrize("listed, other", DIFFERENT)
def test_listed_canonical_keeps_different_words(listed, other):
    assert _canonical([other], [listed]) == [other]


@pytest.mark.parametrize("a, b", DIFFERENT)
def test_every_comparing_key_tells_them_apart(a, b):
    for key in (spelling_key, _exact_name_key, _norm, _compare_key, company_key):
        assert key(a) != key(b), key.__name__
    assert closest_canonical_key(spelling_key(a), {spelling_key(b)}) is None
    assert closest_key(spelling_key(a), {spelling_key(b)}) is None


@pytest.mark.parametrize("word", ["côté", "Montréal", "ক\u09cbল", "বাড়ি"])
def test_composed_and_decomposed_are_one_word(word):
    composed, decomposed = unicodedata.normalize("NFC", word), unicodedata.normalize("NFD", word)
    for key in (spelling_key, _exact_name_key, _norm, _compare_key, company_key):
        assert key(composed) == key(decomposed), key.__name__
    assert _canonical([composed] * 10 + [decomposed] * 3) == [composed] * 13


def test_capitals_spacing_and_real_typos_still_merge():
    values = ["Côté Nord"] * 10 + ["  côté   NORD ", "C++"] + ["Dhaka"] * 3
    assert _canonical(values) == ["Côté Nord"] * 11 + ["C++"] + ["Dhaka"] * 3
    assert _canonical(["Partner"] * 10 + ["Partnr"]) == ["Partner"] * 11
    assert spelling_key("A.B.C  Traders") == "abc traders"
    assert _compare_key("+1 (555) 123-4567") == _compare_key("1 555 123 4567")


def test_client_names_with_vowel_signs_get_their_own_settings_file():
    assert safe_client_name("কাল") != safe_client_name("কিল")
    assert safe_client_name("Acme Ltd.") == "acme_ltd"
