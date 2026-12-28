"""Kinds of email addresses: role mailboxes (info@), throw-away domains, and typos of well-known providers."""

from collections import Counter

ROLE_NAMES = {"info", "sales", "support", "contact", "admin", "office", "hello", "hi", "team", "mail", "enquiries",
              "enquiry", "inquiries", "inquiry", "service", "services", "help", "billing", "accounts", "accounting",
              "finance", "hr", "jobs", "careers", "marketing", "press", "media", "webmaster", "postmaster", "noreply",
              "no-reply", "donotreply", "do-not-reply", "reception", "general", "orders", "booking", "bookings",
              "feedback", "newsletter", "abuse", "privacy", "legal", "procurement", "purchasing", "customerservice",
              "customer-service", "customercare", "hostmaster", "root", "mailer-daemon"}
DISPOSABLE = {
    "mailinator.com", "guerrillamail.com", "guerrillamail.net", "guerrillamail.org", "guerrillamail.biz", "sharklasers.com",
    "grr.la", "10minutemail.com", "10minutemail.net", "tempmail.com", "temp-mail.org", "temp-mail.io", "tempmail.net",
    "tempmailo.com", "yopmail.com", "yopmail.net", "yopmail.fr", "trashmail.com", "trashmail.net", "trashmail.de",
    "getnada.com", "nada.email", "throwawaymail.com", "maildrop.cc", "dispostable.com", "fakeinbox.com", "mailnesia.com",
    "mintemail.com", "mytemp.email", "spambox.us", "spamgourmet.com", "tmpmail.org", "tmpmail.net", "burnermail.io",
    "emailondeck.com", "mohmal.com", "moakt.com", "mailcatch.com", "mailforspam.com", "discard.email", "fakemailgenerator.com",
    "armyspy.com", "cuvox.de", "dayrep.com", "einrot.com", "fleckens.hu", "gustr.com", "jourrapide.com", "rhyta.com",
    "superrito.com", "teleworm.us", "33mail.com", "anonbox.net", "inboxbear.com", "luxusmail.org", "mailtemp.info",
    "tempinbox.com", "tempr.email", "throwam.com", "trbvm.com", "wegwerfmail.de", "wegwerfmail.net", "zetmail.com",
    "emailfake.com", "email-fake.com", "tempail.com", "internxt.com_", "mail.tm", "1secmail.com", "1secmail.org",
    "1secmail.net", "dropmail.me", "harakirimail.com", "incognitomail.com", "instantemailaddress.com", "jetable.org",
    "mailexpire.com", "mailmoat.com", "mt2015.com", "nowmymail.com", "owlymail.com", "puremail.top_", "sogetthis.com",
    "spam4.me", "tempemail.net", "temporaryemail.net", "yepmail.net_", "mailpoof.com", "mailsac.com", "inboxkitten.com",
}
DISPOSABLE = {d for d in DISPOSABLE if not d.endswith("_")}
# Providers whose misspelled domains are fixed. Only a close single typo is changed, never a domain that is used often.
PROVIDERS = ["gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "icloud.com", "aol.com", "live.com", "msn.com",
             "protonmail.com", "gmx.com", "yandex.com", "mail.com"]
TYPO_TABLE = {
    "gmial.com": "gmail.com", "gmai.com": "gmail.com", "gamil.com": "gmail.com", "gmail.co": "gmail.com",
    "gmail.con": "gmail.com", "gmail.cm": "gmail.com", "gnail.com": "gmail.com", "gmaill.com": "gmail.com",
    "gmal.com": "gmail.com", "gmeil.com": "gmail.com", "gmail.om": "gmail.com", "gmail.comm": "gmail.com",
    "googlemail.con": "googlemail.com", "hotmial.com": "hotmail.com", "hotmai.com": "hotmail.com",
    "hotmal.com": "hotmail.com", "hotmail.con": "hotmail.com", "hotmail.co": "hotmail.com", "homail.com": "hotmail.com",
    "hotnail.com": "hotmail.com", "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com", "yahoo.con": "yahoo.com",
    "yahoo.co": "yahoo.com", "yhoo.com": "yahoo.com", "yaoo.com": "yahoo.com", "outlok.com": "outlook.com",
    "outllook.com": "outlook.com", "outlook.con": "outlook.com", "outloo.com": "outlook.com", "iclod.com": "icloud.com",
    "icoud.com": "icloud.com", "icloud.con": "icloud.com", "protonmail.con": "protonmail.com",
}


def is_role(email):
    local = email.split("@")[0].lower()
    return local in ROLE_NAMES or local.replace(".", "").replace("_", "") in ROLE_NAMES


def is_disposable(email):
    domain = email.rsplit("@", 1)[-1].lower()
    return domain in DISPOSABLE or any(domain.endswith("." + d) for d in DISPOSABLE)


def domain_fixes(emails):
    """{domain: corrected domain} for the domains in a list of emails.
    A domain of the typo table (gmial.com) is corrected unless it is common: used 3 times or more AND at least a fifth
    as often as the correct domain (then it is probably a real domain of its own)."""
    counts = Counter(e.rsplit("@", 1)[-1].lower() for e in emails if e.count("@") == 1)
    fixes = {}
    for domain, count in counts.items():
        target = TYPO_TABLE.get(domain)
        if target and domain not in PROVIDERS and (count < 3 or counts.get(target, 0) >= 5 * count):
            fixes[domain] = target
    return fixes
