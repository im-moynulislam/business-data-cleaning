"""Fixes typos in email domains."""

from cleaner.rules.changes import merge_changes
from cleaner.rules.email_kinds import domain_fixes
from cleaner.rules.spelling import closest_key, lev, spelling_key


def apply_email_domains(cleaned, original, changes, settings):
    """gmial.com -> gmail.com, but only for a domain that is 1-2 letters away from one of the client's domains."""
    cleaned, updates = cleaned.copy(), []
    for column, spec in settings["columns"].items():
        domains = spec.get("email_domains")
        if not domains or column not in cleaned.columns:
            continue
        known = {d.strip().lower() for d in domains}
        keys = {spelling_key(d): d for d in known}
        for row, value in cleaned[column][cleaned[column] != ""].items():
            if value.count("@") != 1:
                continue
            local, domain = value.split("@")
            if domain.lower() in known:
                continue
            hit = closest_key(spelling_key(domain), keys)
            if hit is not None and lev(domain.lower(), keys[hit]) <= 2:
                new = f"{local}@{keys[hit]}"
                cleaned.at[row, column] = new
                updates.append((row, column, new, f"email domain corrected: {domain} -> {keys[hit]}"))
    return cleaned, merge_changes(changes, updates, original)


def apply_email_typos(cleaned, original, changes, settings):
    """gmial.com -> gmail.com for the well-known providers (email_typos: true). A domain that appears
    3 times or more (and a fifth as often as the correct domain) is left alone: it is probably a real company."""
    cleaned, updates = cleaned.copy(), []
    for column, spec in settings["columns"].items():
        if not spec.get("email_typos") or column not in cleaned.columns:
            continue
        fixes = domain_fixes(cleaned[column][cleaned[column] != ""])
        if not fixes:
            continue
        for row, value in cleaned[column][cleaned[column] != ""].items():
            if value.count("@") != 1:
                continue
            local, domain = value.split("@")
            if domain.lower() in fixes:
                new = f"{local}@{fixes[domain.lower()]}"
                cleaned.at[row, column] = new
                updates.append((row, column, new, f"email domain corrected: {domain} -> {fixes[domain.lower()]}"))
    return cleaned, merge_changes(changes, updates, original)
