"""Guard against committing or tracking client data files in Git.

Usage:
    python tools/check_no_client_data.py --staged   # pre-commit hook
    python tools/check_no_client_data.py --tracked  # CI workflow (default)

Prints file paths only—never file contents.
"""

import argparse
from pathlib import PurePosixPath
import subprocess
import sys

DATA_EXTENSIONS = frozenset({
    ".csv", ".tsv", ".xlsx", ".xlsm", ".xls", ".xlsb", ".ods",
    ".json", ".jsonl", ".ndjson", ".db", ".sqlite", ".sqlite3",
    ".zip", ".pdf", ".txt", ".tab",
})

# The project's own files that are allowed even though they match DATA_EXTENSIONS
# (besides samples/, tests/, and clients/example_*.json).
ALLOWED_CONFIG_FILES = frozenset({"requirements.txt", "requirements-dev.txt", "START_HERE.txt",
                                  "clients/README.txt"})


def is_allowed(path_text):
    """Return True if path_text is safe to track or commit."""
    norm = path_text.replace("\\", "/").removeprefix("./")
    p = PurePosixPath(norm)
    if p.suffix.lower() not in DATA_EXTENSIONS:
        return True
    if norm in ALLOWED_CONFIG_FILES:
        return True
    parts = p.parts
    if parts and parts[0] in ("samples", "tests"):
        return True
    if len(parts) == 2 and parts[0] == "clients" and parts[1].startswith("example_") and p.suffix.lower() == ".json":
        return True
    return False


def find_disallowed(paths):
    """Return sorted list of disallowed data file paths."""
    return sorted({p.replace("\\", "/") for p in paths if p and not is_allowed(p)})


def _git_paths(args):
    """Read NUL-separated paths from git without quoting non-English names."""
    cmd = ["git", "-c", "core.quotepath=false", *args]
    res = subprocess.run(cmd, capture_output=True, check=False)
    if res.returncode != 0:
        raise RuntimeError("Could not list git files.")
    return [item for item in res.stdout.decode("utf-8", errors="replace").split("\0") if item]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Refuse staged or tracked client data files.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--staged", action="store_true", help="Check staged files (for pre-commit).")
    group.add_argument("--tracked", action="store_true", help="Check all tracked files (for CI).")
    parser.add_argument("--paths", nargs="*", help="Check explicit paths instead of querying git.")
    args = parser.parse_args(argv)

    try:
        if args.paths is not None:
            paths = args.paths
        elif args.staged:
            paths = _git_paths(["diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"])
        else:
            paths = _git_paths(["ls-files", "-z"])
    except (OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    bad = find_disallowed(paths)
    if bad:
        print("Refused: possible client data file(s) found outside allowed folders:", file=sys.stderr)
        for path in bad:
            print(f"  {path}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
