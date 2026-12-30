"""Safety limits and pre-read checks for untrusted client input files."""

import codecs
import zipfile
from pathlib import Path

from cleaner.errors import CleanerError

# Lower these constants in tests to avoid creating huge files on disk.
MAX_FILE_BYTES = 500 * 1024 * 1024
MAX_ZIP_UNCOMPRESSED_BYTES = int(1.5 * 1024 * 1024 * 1024)
MAX_ZIP_ENTRY_BYTES = 100 * 1024 * 1024
MAX_ZIP_RATIO = 200

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
PASSWORD_MSG = (
    "This Excel file is password protected. "
    "Set ROWMEND_FILE_PASSWORD in PowerShell "
    '($env:ROWMEND_FILE_PASSWORD="your-password") and try again, '
    "or Remove the password in Excel first."
)


def check_file_size(path):
    """Raise CleanerError if the input file exceeds MAX_FILE_BYTES."""
    size = Path(path).stat().st_size
    if size > MAX_FILE_BYTES:
        mb = MAX_FILE_BYTES / (1024 * 1024)
        raise CleanerError(f"This file is too large (over {mb:.0f} MB).")


def check_zip_limits(zf, label="This Excel file", password_msg=PASSWORD_MSG):
    """Validate encryption, total uncompressed size and compression ratio of an open ZipFile."""
    total = 0
    for info in zf.infolist():
        if info.flag_bits & 0x1:
            raise CleanerError(password_msg)
        total += info.file_size
        if total > MAX_ZIP_UNCOMPRESSED_BYTES:
            raise CleanerError(f"{label} is too large when uncompressed.")
        if info.file_size > MAX_ZIP_ENTRY_BYTES:
            if info.compress_size == 0 or info.file_size / info.compress_size > MAX_ZIP_RATIO:
                raise CleanerError(f"{label} has an entry that compresses too much and may be unsafe.")


def check_excel_zip(path):
    """Validate an .xlsx/.xlsm container before openpyxl opens it."""
    path = Path(path)
    try:
        with path.open("rb") as fh:
            header = fh.read(len(OLE_MAGIC))
    except OSError as error:
        raise CleanerError(f"Could not open the Excel file ({error}).")
    if header == OLE_MAGIC:
        raise CleanerError(PASSWORD_MSG)
    try:
        with zipfile.ZipFile(path, "r") as zf:
            check_zip_limits(zf)
    except (zipfile.BadZipFile, OSError):
        raise CleanerError("This Excel file is not a valid zip archive (.xlsx/.xlsm).")


def _looks_like_utf16(raw, encoding):
    """Return True if raw bytes are declared or detected as UTF-16."""
    enc = str(encoding or "auto").lower()
    if enc != "auto":
        try:  # "utf16", "UTF_16" and "utf-16-le" are all the same family
            return codecs.lookup(enc).name.startswith("utf-16")
        except LookupError:
            return False
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return True
    # Same BOM-less UTF-16-LE check used by cleaner.io.sniff.decode_bytes.
    if len(raw) >= 4 and raw[1:40:2].count(0) >= 0.3 * len(raw[1:40:2]) and raw[0:40:2].count(0) == 0:
        return True
    return False


def check_text_file(path, encoding="auto"):
    """Raise CleanerError if a CSV/text file contains NUL bytes and is not UTF-16."""
    with Path(path).open("rb") as handle:
        chunk = handle.read(65536)
        if _looks_like_utf16(chunk, encoding):
            return
        while chunk:
            if b"\x00" in chunk:
                raise CleanerError("This text file contains NUL bytes and is not UTF-16.")
            chunk = handle.read(65536)
