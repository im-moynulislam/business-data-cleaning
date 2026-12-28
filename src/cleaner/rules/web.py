"""Website addresses and LinkedIn links."""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING = re.compile(r"^(utm_.*|fbclid|gclid|msclkid|mc_cid|mc_eid|ref|ref_src|igshid|_hsenc|_hsmi)$", re.I)
HOST = re.compile(r"^(?=.{1,253}$)([^\W_](?:[\w-]{0,61}[^\W_])?\.)+[^\W\d_]{2,}$")


def _parts(value):
    text = value.strip().strip("<>\"'").strip()
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", text):
        text = "https://" + text.lstrip("/")
    try:
        return urlsplit(text)
    except ValueError:
        return None


def clean_url(value, style="clean"):
    """style "domain": example.com.  "clean": https://example.com/path (no www, no tracking, no #fragment).
    "https": like clean, and http:// becomes https://.
    "linkedin": https://www.linkedin.com/in/name. A value that is not a web address is returned unchanged."""
    parts = _parts(value)
    if parts is None or " " in value.strip():
        return value
    host = (parts.hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    if not HOST.match(host):
        return value
    if style == "domain":
        return host
    if style == "linkedin":
        match = re.fullmatch(r"/?(in|company|school)/([^/?#]+)/?.*", parts.path or "", re.I)
        if not (host.endswith("linkedin.com") and match):
            return value
        return f"https://www.linkedin.com/{match.group(1).lower()}/{match.group(2).lower()}"
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.match(k)])
    path = parts.path.rstrip("/")
    scheme = "http" if parts.scheme.lower() == "http" and style != "https" else "https"
    port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
    return urlunsplit((scheme, host + port, path, query, ""))


def is_url(value, style="clean"):
    if style == "https":
        style = "clean"
    if style == "domain":
        return bool(HOST.match(value))
    if style == "linkedin":
        return bool(re.fullmatch(r"https://www\.linkedin\.com/(in|company|school)/[^/?#\s]+", value))
    parts = _parts(value)
    return parts is not None and " " not in value and bool(HOST.match((parts.hostname or "").lower())) and "://" in value
