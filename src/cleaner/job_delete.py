"""Delete a job folder without ever following symlinks or Windows junctions."""

import os, stat
from pathlib import Path


def _is_link(path):
    """True for symlinks and Windows junctions (also on Python 3.10 and 3.11)."""
    if path.is_symlink():
        return True
    try:  # st_reparse_tag exists only on Windows; 0xA0000003 marks a junction.
        return getattr(os.lstat(path), "st_reparse_tag", 0) == 0xA0000003
    except OSError:
        return False


def _remove_file(path):
    """Delete one file or link; a read-only file is made writable first (Windows)."""
    try:
        path.unlink()
    except PermissionError:
        if _is_link(path):
            raise
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
        path.unlink()


def _safe_rmtree(folder, keep=None):
    """Delete a folder without following links. The file named keep goes last."""
    with os.scandir(folder) as entries:
        items = list(entries)
    for entry in items:
        p = Path(entry.path)
        if entry.name == keep:
            continue
        if _is_link(p) or not entry.is_dir(follow_symlinks=False):
            _remove_file(p)
        else:
            _safe_rmtree(p)
    if keep:  # only reached when everything else is gone, so a retry stays possible
        _remove_file(folder / keep)
    folder.rmdir()
