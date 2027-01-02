"""Unsubscribe and consent columns and values in other languages (made-up data only)."""

import unicodedata

import pandas as pd
import pytest

from cleaner import export_map, exports
from cleaner.advisor import _is_consent_col as advisor_sees
from cleaner.checks.merge import _merge_wins_mode, merge_duplicate_rows, review_lost_refusals
from cleaner.consent_terms import is_consent_column
from cleaner.errors import CleanerError
from cleaner.pipeline import clean_file

# language: (block column, consent column, yes, no, the word for "unsubscribed")
LANGUAGES = {
    "english": ("unsubscribed", "consent", "yes", "no", "unsubscribed"),
    "french": ("Désabonné", "abonné", "oui", "non", "désabonné"),
    "spanish": ("Baja", "suscrito", "sí", "no", "baja"),
    "german": ("abgemeldet", "Einwilligung", "ja", "nein", "abgemeldet"),
    "portuguese": ("descadastrado", "consentimento", "sim", "não", "descadastrado"),
    "italian": ("disiscritto", "consenso", "sì", "no", "disiscritto"),
    "dutch": ("afgemeld", "toestemming", "ja", "nee", "afgemeld"),
    "bangla": ("আনসাবস্ক্রাইব", "সম্মতি", "হ্যাঁ", "না", "আনসাবস্ক্রাইব"),
}
BLOCK_NAMES = [
    "désabonné", "DESABONNE", "Désinscrit", "ne pas contacter", "NePasContacter", "non abonné",
    "baja", "Fecha de baja", "no contactar", "No llamar", "abgemeldet", "Nicht kontaktieren",
    "Newsletterabmeldung", "Werbesperre", "descadastrado", "Não contactar", "disiscritto",
    "non contattare", "afgemeld", "Uitgeschreven", "niet bellen", "যোগাযোগ করবেন না",
    "ইমেইল করবেন না", "অসম্মতি", "sans consentement", "do not email", "opted-out", "Bounced",
]
CONSENT_NAMES = [
    "consentement", "Abonné", "consentimiento", "suscrito", "Einwilligung", "consentimento",
    "consenso", "toestemming", "সম্মতি", "অনুমতি", "inscrit newsletter", "OptIn", "subscribed",
]
LOOK_ALIKES = [
    "Baja California", "database", "abonnement_price", "abonnement", "Anmeldedatum", "Nom",
    "consensus", "sim_card", "non_contact_hours", "Baja temperatura", "ville", "যোগাযোগ",
]


def _merge(column, first, second, survivor):
    rows = pd.DataFrame({"email": ["a@example.com"] * 2, column: [first, second]}, index=[2, 3])
    changes = pd.DataFrame(columns=["source_row", "record_id", "column", "old_value", "new_value",
                                    "action", "applied_to"])
    group = {"columns": ["email"], "action": "merge", "survivor": survivor}
    out, _, _, conflicts = merge_duplicate_rows(
        rows, rows.copy(), changes, {"columns": {"email": {}}, "duplicate_groups": [group]})
    return out[column].iloc[0 if survivor == "first" else 1], conflicts


@pytest.mark.parametrize("survivor", ["first", "last"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_merge_keeps_the_refusal_whichever_row_is_kept(language, survivor):
    block, consent, yes, no, gone = LANGUAGES[language]
    for column, refusal, other in ((block, yes, no), (block, gone, no), (consent, no, yes), (consent, gone, yes)):
        for pair in ((refusal, other), (other, refusal)):
            kept, conflicts = _merge(column, *pair, survivor)
            assert kept == refusal, (column, pair)
            assert conflicts == {}, (column, pair)


@pytest.mark.parametrize("language", LANGUAGES)
def test_export_stops_on_an_unmapped_column(tmp_path, language):
    block, consent, yes, no, _ = LANGUAGES[language]
    for number, column in enumerate((block, consent)):
        run = tmp_path / str(number)
        run.mkdir()
        pd.DataFrame({"email": ["a@example.com"], column: [no]}).to_csv(
            run / "x_cleaned.csv", index=False, encoding="utf-8-sig")
        with pytest.raises(CleanerError, match="not mapped"):
            exports.export_run(run, "hubspot")
        assert export_map.suggest_map(["email", column], "hubspot")[0][column] == ""
        assert advisor_sees(column)


@pytest.mark.parametrize("form", ["NFC", "NFD"])
def test_names_in_both_directions(form):
    for name in BLOCK_NAMES:
        assert _merge_wins_mode(unicodedata.normalize(form, name), {}) == "yes", name
    for name in CONSENT_NAMES:
        assert _merge_wins_mode(unicodedata.normalize(form, name), {}) == "no", name


@pytest.mark.parametrize("name", LOOK_ALIKES)
def test_look_alikes_are_not_caught(name):
    assert _merge_wins_mode(name, {}) == "off"
    assert not is_consent_column(name)
    assert not advisor_sees(name)


def test_alias_is_read_and_setting_still_overrides():
    assert _merge_wins_mode("flag", {"columns": {"flag": {"aliases": ["Désabonné"]}}}) == "yes"
    assert _merge_wins_mode("désabonné", {"columns": {"désabonné": {"merge_wins": "off"}}}) == "off"


def test_unclear_value_goes_to_review():
    _, conflicts = _merge("désabonné", "peut-être", "non", "first")
    assert conflicts


def test_vowel_signs_are_never_stripped():
    kept, conflicts = _merge("সম্মতি", "হ্যাঁ", "ন", "first")  # "ন" is not "না"
    assert conflicts and kept == "হ্যাঁ"


def test_rejected_duplicate_with_a_refusal_is_reviewed():
    table = pd.DataFrame({"désabonné": ["non", "oui"]}, index=[2, 3])
    reviews = {2: []}
    review_lost_refusals(table, {3: ["Duplicate email, first seen on row 2"]}, reviews, {"columns": {}})
    assert reviews[2]


def test_whole_run_in_french(tmp_path):
    source = tmp_path / "in.csv"
    pd.DataFrame({"email": ["a@example.com"] * 2, "Désabonné": ["non", "oui"]}).to_csv(
        source, index=False, encoding="utf-8-sig")
    settings = {"columns": {"email": {"type": "email"}, "Désabonné": {}}, "excel_report": False,
                "duplicate_groups": [{"columns": ["email"], "action": "merge", "survivor": "first"}]}
    folder = clean_file(source, settings, "t", tmp_path / "out")["folder"]
    cleaned = pd.read_csv(folder / "t_cleaned.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    assert cleaned["Désabonné"].tolist() == ["oui"]


# A consent word with "no" or "withdrawn" beside it: yes may mean refused, so nothing is guessed.
NEGATED_NAMES = [
    "no consent", "Not Subscribed", "NonSubscribed", "no opt in", "consent withdrawn", "Consent revoked",
    "retrait du consentement", "consentement retiré", "consentement refusé", "consentimiento revocado",
    "no acepta publicidad", "nicht eingewilligt", "Einwilligung widerrufen", "Widerruf der Einwilligung",
    "não aceita publicidade", "consentimento revogado", "consenso revocato", "toestemming ingetrokken",
    "সম্মতি প্রত্যাহার", "সম্মতি নেই",
    "not unsubscribed", "NotUnsubscribed", "not opted out", "no opt-out", "not bounced", "pas désabonné",
    "nicht abgemeldet", "niet afgemeld", "non disiscritto",
]
MORE_BLOCK_NAMES = [
    "Un-subscribed", "Un Subscribed", "NoContact", "pas abonné", "pas inscrit", "ne souhaite pas être contacté",
    "Baja comunicaciones", "Solicitó baja", "nicht abonniert", "kein Newsletter", "keine E-Mails",
    "Werbewiderspruch", "cancelou inscrição", "não perturbe", "cancellato dalla newsletter",
    "non disturbare", "niet geabonneerd", "niet akkoord", "geen nieuwsbrief", "ইমেল করবেন না", "এসএমএস করবেন না",
]
PLAIN_CONSENT_NAMES = [
    "Consent Y/N", "Consent (yes/no)", "Consent No.", "oui/non abonné", "Einwilligung ja/nein",
    "সম্মতি (হ্যাঁ/না)", "Statut des abonnés",
]


@pytest.mark.parametrize("survivor", ["first", "last"])
@pytest.mark.parametrize("name", NEGATED_NAMES)
def test_negated_consent_name_never_picks_a_winner(name, survivor):
    for pair in (("yes", "no"), ("no", "yes")):
        kept, conflicts = _merge(name, *pair, survivor)
        assert conflicts, pair
        assert kept == pair[0 if survivor == "first" else 1]  # the kept row is not overwritten
    assert _merge(name, "yes", "yes", survivor)[1] == {}
    assert is_consent_column(name)
    assert export_map.suggest_map([name], "hubspot")[0][name] == ""


def test_rejected_duplicate_in_a_negated_column_is_reviewed():
    table = pd.DataFrame({"consent withdrawn": ["no", "yes"]}, index=[2, 3])
    reviews = {2: []}
    review_lost_refusals(table, {3: ["Duplicate email, first seen on row 2"]}, reviews, {"columns": {}})
    assert reviews[2]


def test_more_block_and_plain_consent_names():
    for name in MORE_BLOCK_NAMES:
        assert _merge_wins_mode(name, {}) == "yes", name
    for name in PLAIN_CONSENT_NAMES:
        assert _merge_wins_mode(name, {}) == "no", name
