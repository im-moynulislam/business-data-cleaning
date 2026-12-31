"""The one place for unsubscribe and consent words, used by merge, export and advisor.

A BLOCK column says "do not contact" (yes = blocked). A CONSENT column says "may contact"
(no = refused). Block is always checked first. A consent word that is negated or withdrawn
("no consent") is "unsure": its direction is never guessed. No word list is complete.
"""

import re
import unicodedata


def _fold(text):
    """Lower case, without Latin accents. Vowel signs of Bangla, Hindi etc. stay."""
    kept, latin = [], False
    for ch in unicodedata.normalize("NFKD", str(text).casefold()):
        if unicodedata.combining(ch) and latin:
            continue
        if not unicodedata.category(ch).startswith("M"):
            latin = unicodedata.name(ch, "").startswith("LATIN")
        if unicodedata.category(ch) != "Cf":  # invisible joiners
            kept.append(ch)
    return unicodedata.normalize("NFC", "".join(kept))


def value_key(value):
    """One spelling for a cell value: " Sí " and "si" are the same."""
    return " ".join(_fold(value).split())


def _words(name):
    """'NePasContacter2' -> ['ne', 'pas', 'contacter', '2']."""
    text = unicodedata.normalize("NFC", str(name))
    text = "".join(" " + c if i and c.isupper() and text[i - 1].islower() else c for i, c in enumerate(text))
    text = "".join(c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in _fold(text))
    return re.sub(r"(?<=\d)(?=\D)|(?<=\D)(?=\d)", " ", text).split()


def _keys(phrases):
    """Phrases written with commas, each folded and joined: "ne pas contacter" -> "nepascontacter"."""
    return {"".join(_words(p)) for p in phrases.split(",")}


# English: found anywhere inside the name, exactly as before.
ENGLISH_BLOCK = ("unsub", "opt_out", "optout", "opted_out", "optedout", "do_not", "donot", "no_contact", "dnc",
                 "bounce")
ENGLISH_CONSENT = ("opt_in", "optin", "opted_in", "optedin", "consent", "subscribed")

# Other languages: whole words, or words written together.
BLOCK_PHRASES = _keys(
    # French
    "ne pas contacter, ne plus contacter, ne pas appeler, ne pas envoyer, non abonné, pas de consentement,"
    "sans consentement, refus, opposition,"
    # Spanish
    "no contactar, no llamar, no enviar, no suscrito, sin consentimiento, rebotado,"
    # German
    "nicht kontaktieren, nicht anrufen, keine werbung, kontaktsperre, werbesperre, keine einwilligung,"
    "ohne einwilligung, widerspruch, unzustellbar,"
    # Portuguese
    "não contactar, não contatar, não ligar, não enviar, não inscrito, sem consentimento, optou por sair,"
    # Italian
    "non contattare, non chiamare, non inviare, non iscritto, senza consenso, rimbalzato,"
    # More ways to say it
    "pas abonné, pas inscrit, ne pas déranger, ne souhaite pas, ne souhaite plus, no molestar, nicht stören,"
    "nicht abonniert, kein newsletter, keine e mail, keine e mails, keine email, keine emails, keine mails,"
    "cancelou inscrição, não perturbe, non disturbare, cancellato, cancellata,"
    # Dutch
    "niet storen, niet geabonneerd, niet akkoord, geen nieuwsbrief, geen mail, geen e mail,"
    "niet contacteren, niet benaderen, niet bellen, niet mailen, niet ingeschreven, geen reclame,"
    "geen toestemming,"
    # Bangla
    "যোগাযোগ করবেন না, যোগাযোগ নয়, ইমেল করবেন না, ইমেইল করবেন না, এসএমএস করবেন না, মেইল করবেন না, ফোন করবেন না, কল করবেন না, সদস্যতা বাতিল")
CONSENT_PHRASES = _keys(
    "abonné, abonnée, abonnés, inscrit newsletter, accord marketing,"  # French
    "suscrito, suscrita, suscripto, suscriptor, acepta publicidad,"  # Spanish
    "zustimmung, einverstanden, einverständnis, abonniert, abonnent,"  # German
    "inscrito, subscrito, assinante, aceita publicidade,"  # Portuguese
    "consenso, iscritto, iscritta,"  # Italian
    "ingeschreven, geabonneerd, abonnee, aangemeld,"  # Dutch
    "অনুমতি, গ্রাহক সম্মতি")  # Bangla

# Stems also match inside a longer word (German and Dutch compounds).
BLOCK_STEMS = _keys("desabonn, desinscri, desuscri, abgemeld, abmeld, abbestell, descadastr, disiscri,"
                    "werbewiderspruch, afgemeld, afmeld, uitgeschreven, uitschrijv, আনসাবস্ক্রাইব, অসম্মতি")
CONSENT_STEMS = _keys("consentim, einwillig, eingewillig, toestemming, সম্মতি, সাবস্ক্রাইব")

# "baja" also means "low" or "lower" (Baja California), so it counts only beside these words.
BAJA_COMPANY = _keys("fecha, de, del, la, el, en, dado, dada, dar, email, mail, correo, newsletter, boletín,"
                     "publicidad, marketing, sms, lista, mailing, cliente, estado, motivo, solicitud, solicitó, solicitada,"
                     "pidió, comunicación, comunicaciones, voluntaria, definitiva")

# A negator counts when it stands before the consent word; a withdrawal word counts anywhere.
NEGATORS = _keys("no, not, non, pas, sans, nicht, kein, keine, keinen, ohne, não, sem, niet, geen, sin, senza,"
                 "never, nie, jamais, nunca, mai, nooit")
NEGATED_STARTS = ("notsubscri", "nonsubscri", "noconsent", "nooptin", "notoptedin", "notconsent", "notunsub",
                  "notoptedout", "notbounced")
WITHDRAWN = _keys(
    "withdrawn, withdrew, revoked, refused, declined, denied, rejected, expired, retrait, retiré, retirée,"
    "refusé, refusée, révoqué, révoquée, expiré, revocado, revocada, retirado, retirada, rechazado, rechazada,"
    "caducado, revogado, revogada, recusado, negado, revocato, revocata, rifiutato, negato, ritirato,"
    "widerrufen, widerruf, abgelehnt, verweigert, zurückgezogen, abgelaufen, ingetrokken, geweigerd,"
    "afgewezen, প্রত্যাহার, বাতিল, না, নাই, নেই, নয়, দেননি, দেয়নি")
LATE_NEGATORS = _keys("not, never, none, without, missing, pending, unknown, unconfirmed")
YES_NO_PAIRS = [tuple(_words(p)) for p in ("yes no, y n, oui non, sí no, ja nein, sim não, sì no, ja nee,"
                                           "হ্যাঁ না").split(",")]


def _without_yes_no(words):
    """Drop "(yes/no)" and the like: such a pair is a hint about the values, not a negation."""
    kept, i = [], 0
    while i < len(words):
        pair = tuple(words[i:i + 2])
        if pair in YES_NO_PAIRS or pair[::-1] in YES_NO_PAIRS:
            i += 2
        else:
            kept.append(words[i])
            i += 1
    return kept


def column_kind(name):
    """Return "block", "unsure", "consent" or "" for a column name or alias."""
    plain = re.sub(r"_+", "_", "".join(
        c if c.isalnum() or unicodedata.category(c).startswith("M") else "_" for c in _fold(name)))
    words = _without_yes_no(_words(name))
    runs = {"".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, len(words) + 1)}
    others = {w for w in words if w != "baja" and not w.isdigit()}
    # "des abonnés" is French for "of the subscribers", not "désabonnés".
    joined = "".join(w for w, after in zip(words, words[1:] + [""])
                     if not (w == "des" and after.startswith("abonn") and after.endswith(("s", "ts"))))
    # "Un-subscribed", "NoContact": the English block words with the punctuation taken out.
    squeezed = any(r.startswith(("unsub", "optout", "optedout", "nocontact", "donot")) for r in runs)
    # "not unsubscribed", "pas désabonné": the block word itself is negated.
    if any(w.startswith(NEGATED_STARTS[-3:]) for w in words) or any(
            w in NEGATORS and ("".join(words[i + 1:i + 3]).startswith(("unsub", "optout", "optedout", "bounce"))
                               or any(s in words[i + 1] for s in BLOCK_STEMS))
            for i, w in enumerate(words[:-1])):
        return "unsure"
    if (squeezed or any(t in plain for t in ENGLISH_BLOCK) or runs & BLOCK_PHRASES
            or any(s in joined for s in BLOCK_STEMS)
            or ("baja" in words and others <= BAJA_COMPANY)):
        return "block"
    hits = [i for i, w in enumerate(words) if any(s in w for s in CONSENT_STEMS)
            or any("".join(words[i:j]) in CONSENT_PHRASES for j in range(i + 1, len(words) + 1))
            or any("".join(words[i:i + 2]).startswith(t.replace("_", "")) for t in ENGLISH_CONSENT)]
    if not (hits or any(t in plain for t in ENGLISH_CONSENT) or runs & CONSENT_PHRASES
            or any(s in joined for s in CONSENT_STEMS)):
        return ""
    negated = (any(w in NEGATORS for w in words[:max(hits, default=0)])
               # "consent not given", "subscribed: no longer": the negation can stand behind the word too.
               or any(w in LATE_NEGATORS for w in words[min(hits, default=len(words)) + 1:])
               or "nolonger" in "".join(words))
    if negated or set(words) & WITHDRAWN or any(w.startswith(NEGATED_STARTS) for w in words):
        return "unsure"
    return "consent"


def is_consent_column(name):
    """True for any block or consent column."""
    return column_kind(name) != ""


# ---- values ----
def _values(text):
    return {value_key(v) for v in text.split(",")}


YES = _values("yes, y, true, 1, x, oui, sí, ja, sim, sì, হ্যাঁ, হাঁ")
NO = _values("no, n, false, 0, non, nein, não, nee, না")
UNSUBSCRIBED = _values(
    "unsubscribed, opted out, désabonné, désabonnée, désinscrit, désinscrite, baja, de baja, dado de baja,"
    "dada de baja, abgemeldet, abbestellt, descadastrado, descadastrada, disiscritto, disiscritta,"
    "afgemeld, uitgeschreven, আনসাবস্ক্রাইব, আনসাবস্ক্রাইবড")
SUBSCRIBED = _values(
    "subscribed, opted in, abonné, abonnée, suscrito, suscrita, abonniert, inscrito, inscrita, iscritto,"
    "iscritta, ingeschreven, সাবস্ক্রাইবড")

BLOCKED = YES | UNSUBSCRIBED | _values(
    "do not contact, bounced, ne pas contacter, no contactar, nicht kontaktieren, não contactar,"
    "non contattare, niet contacteren, যোগাযোগ করবেন না")
NOT_BLOCKED = NO
REFUSED = NO | UNSUBSCRIBED
CONSENTED = YES | SUBSCRIBED


# ---- columns the export may not leave out by itself (their direction is not guessed) ----
# Names that may say who can be mailed, when the values answer yes or no.
PERMISSION_NAMES = ("subscri", "newsletter", "marketing", "permission", "suppress", "gdpr", "mailing",
                    "contactable", "blocked",
                    "noemail", "nomail", "canemail", "canmail", "allowemail", "allowmail", "oktoemail", "emailok", "emailopt",
                    "optstatus", "spam", "complain", "werbung", "publicidad", "infolettre", "nieuwsbrief")
# Cells that say "do not mail", whatever the column is called.
REFUSAL_VALUES = ((UNSUBSCRIBED - {"baja"}) | (BLOCKED - YES - {"baja"}) | _values(
    "unsubscribe, opt out, opt-out, optout, opted-out, suppressed, complained, spam complaint, hard bounce,"
    "not subscribed, non-subscribed, never subscribed, do not email, do not mail"))


def may_hold_refusals(name, values=()):
    """True if leaving this column out could make a person mailable who said no."""
    if is_consent_column(name):
        return True
    said = {value_key(v) for v in values} - {""}
    if said & REFUSAL_VALUES:
        return True
    joined = "".join(_words(name))
    return bool(said) and said <= (YES | NO | SUBSCRIBED) and (joined == "dne" or any(w in joined for w in PERMISSION_NAMES))
