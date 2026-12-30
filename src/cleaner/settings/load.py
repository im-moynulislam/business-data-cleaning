"""Reading and saving one client's settings file (clients/<name>.json)."""

import json
import re
import unicodedata

from cleaner import paths
from cleaner.errors import CleanerError


def safe_client_name(name):
    text = unicodedata.normalize("NFC", str(name).strip().lower())
    # vowel signs and accents are part of the name: two different names must not share one settings file
    kept = "".join(c if c.isalnum() or c in "_-" or unicodedata.category(c)[0] == "M" else " " for c in text)
    clean = re.sub(" +", "_", kept).strip("_")
    if not clean:
        raise CleanerError("Please give the client a name (letters or numbers).")
    return clean


def list_clients():
    return sorted(p.stem for p in paths.CLIENTS_DIR.glob("*.json"))


def load_client(name):
    path = paths.CLIENTS_DIR / f"{safe_client_name(name)}.json"
    if not path.exists():
        raise CleanerError(f"No settings for client '{name}'. Saved clients: "
                           f"{', '.join(list_clients()) or 'none yet'}")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))  # PowerShell 5.1 adds a BOM
    except json.JSONDecodeError as error:
        raise CleanerError(f"'{path.name}' has a typing mistake on line {error.lineno}: {error.msg}")


def save_client(name, settings):
    paths.CLIENTS_DIR.mkdir(exist_ok=True)
    path = paths.CLIENTS_DIR / f"{safe_client_name(name)}.json"
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
