"""Fixes typos in email domains."""

import re

from cleaner.rules.changes import merge_changes
from cleaner.rules.email_kinds import domain_fixes
from cleaner.rules.spelling import closest_key, lev, spelling_key

EMAIL_LIST_SEP = re.compile(r"\s*[,;/|]\s*|\s+or\s+", re.IGNORECASE)


def split_email_list(value):
    """Split a cell holding 2+ email addresses separated by / , ; | or 'or'.
    Returns a list of parts when there are 2+, else None."""
    parts = [p.strip() for p in EMAIL_LIST_SEP.split(str(value).strip())]
    return parts if len(parts) > 1 else None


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


def flag_email_typos(cleaned, settings, flags):
    """When email_typos is off, flag domains that look like a known provider typo without changing them."""
    for column, spec in settings["columns"].items():
        if spec.get("type") != "email" or spec.get("email_typos") or column not in cleaned.columns:
            continue
        series = cleaned[column][cleaned[column] != ""]
        fixes = domain_fixes(series)
        if not fixes:
            continue
        for row, value in series.items():
            if value.count("@") != 1:
                continue
            domain = value.split("@")[1].lower()
            if domain in fixes:
                flags[row].append(f"possible email typo (did you mean {fixes[domain]}?)")
