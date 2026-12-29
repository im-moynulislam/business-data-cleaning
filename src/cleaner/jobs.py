"""Manage private per-client job folders outside cloud-sync directories."""

import argparse, hashlib, json, os, shutil, sys
from datetime import datetime
from pathlib import Path

from cleaner.errors import CleanerError
from cleaner.job_delete import _is_link, _safe_rmtree
from cleaner.settings.load import safe_client_name

DEFAULT_ROOT = Path.home() / "RowMendJobs"
SYNC_NAMES = ("onedrive", "dropbox", "google drive", "icloud")
JOB_FILE = "job.json"
SUBDIRS = ("input", "output", "deliver")


def _check_safe_root(root):
    """Refuse job roots inside cloud-sync folders or a git repository."""
    resolved = Path(root).expanduser().resolve()
    for part in resolved.parts:
        low = part.casefold()
        if any(name in low for name in SYNC_NAMES):
            raise CleanerError(f"Refusing root inside cloud-sync folder '{part}': {resolved}")
    for candidate in (resolved, *resolved.parents):
        if (candidate / ".git").exists():
            raise CleanerError(f"Refusing root inside a git repository: {candidate}")
    return resolved


def _load_job(job_dir):
    """Validate and load job.json from a job folder."""
    path = Path(job_dir).expanduser()
    if _is_link(path):
        raise CleanerError(f"Refusing symlink or junction folder: {path}")
    resolved = path.resolve()
    meta_path = resolved / JOB_FILE
    if not resolved.is_dir() or not meta_path.is_file() or _is_link(meta_path):
        raise CleanerError(f"Not a valid job folder (missing {JOB_FILE}): {path}")
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:  # ValueError: bad JSON or not UTF-8
        raise CleanerError(f"Invalid {JOB_FILE} in {path}: {exc}") from exc
    if (not isinstance(data, dict) or not isinstance(data.get("client"), str)
            or not isinstance(data.get("created"), str) or not isinstance(data.get("files"), list)):
        raise CleanerError(f"Invalid {JOB_FILE} structure in {path}.")
    return resolved, data


def _save_job(job_dir, data):
    (job_dir / JOB_FILE).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _sha256(path):
    """Compute lowercase SHA-256 hex digest in chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def new_job(client, root=None):
    """Create a dated job folder with input/, output/, deliver/, and job.json."""
    safe_root = _check_safe_root(DEFAULT_ROOT if root is None else root)
    safe_root.mkdir(parents=True, exist_ok=True)
    base = f"{datetime.now().strftime('%Y-%m-%d')}_{safe_client_name(client)}"
    number = 1
    while (folder := safe_root / (base if number == 1 else f"{base}_{number}")).exists():
        number += 1
    folder.mkdir()
    for sub in SUBDIRS:
        (folder / sub).mkdir()
    _save_job(folder, {"client": client, "created": datetime.now().isoformat(timespec="seconds"), "files": []})
    return folder


def add_files(job_dir, files):
    """Copy files into input/ (never overwrite or move) and record size + SHA-256."""
    folder, data = _load_job(job_dir)
    input_dir = folder / "input"
    input_dir.mkdir(exist_ok=True)
    pairs, names = [], set()
    for raw in files:  # check every file before copying any
        src = Path(raw).expanduser()
        if not src.is_file():
            raise CleanerError(f"Source file not found: {src}")
        if (input_dir / src.name).exists() or src.name.casefold() in names:
            raise CleanerError(f"Refusing to overwrite existing input file: {src.name}")
        names.add(src.name.casefold())
        pairs.append((src, input_dir / src.name))
    for src, dest in pairs:
        shutil.copy2(src, dest)
        data["files"].append({"name": dest.name, "size": dest.stat().st_size, "sha256": _sha256(dest)})
        _save_job(folder, data)
    return [dest.name for _, dest in pairs]


def check_job(job_dir):
    """Re-hash recorded input files and return a list of problem messages."""
    folder, data = _load_job(job_dir)
    problems = []
    for entry in data["files"]:
        name = entry.get("name", "")
        target = folder / "input" / name
        if not target.is_file():
            problems.append(f"MISSING: {name}")
        elif target.stat().st_size != entry.get("size") or _sha256(target) != entry.get("sha256"):
            problems.append(f"CHANGED: {name}")
    return problems


def list_jobs(root=None):
    """Return list of (folder_path, job_data) for valid jobs under root."""
    base = Path(DEFAULT_ROOT if root is None else root).expanduser()
    if not base.is_dir():
        return []
    found = []
    for item in sorted(base.iterdir()):
        if item.is_dir() and not _is_link(item):
            try:
                found.append(_load_job(item))
            except CleanerError:
                continue
    return found


def delete_job(job_dir, confirm_name=None, prompt_fn=input):
    """Safely delete a validated job folder after explicit folder-name confirmation."""
    raw = Path(job_dir).expanduser()
    if _is_link(raw):
        raise CleanerError(f"Refusing to delete symlink or junction: {raw}")
    resolved = raw.resolve()
    if resolved in (Path.home().resolve(), DEFAULT_ROOT.resolve(), resolved.parent):
        raise CleanerError(f"Refusing to delete protected folder: {resolved}")
    folder, _ = _load_job(resolved)
    file_count = sum(1 for _, _, names in os.walk(folder, followlinks=False) for _ in names)
    print(f"About to delete '{folder.name}' ({file_count} file(s)).")
    print("Note: normal deletion does not securely erase a disk; copies elsewhere are not touched.")
    typed = confirm_name if confirm_name is not None else prompt_fn(f"Type '{folder.name}' to confirm: ")
    if typed != folder.name:
        raise CleanerError("Confirmation name did not match. Nothing was deleted.")
    try:
        _safe_rmtree(folder, keep=JOB_FILE)
    except OSError as exc:
        raise CleanerError("Not everything could be deleted. Close any program using these "
                           "files, then run delete again.") from exc
    print(f"Deleted: {folder}")


def main(argv=None):
    """CLI entry point for RowMend job folder management."""
    parser = argparse.ArgumentParser(description="Manage private per-client RowMend job folders.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_new = sub.add_parser("new"); p_new.add_argument("client"); p_new.add_argument("--root")
    p_add = sub.add_parser("add"); p_add.add_argument("job"); p_add.add_argument("files", nargs="+")
    p_chk = sub.add_parser("check"); p_chk.add_argument("job")
    p_lst = sub.add_parser("list"); p_lst.add_argument("--root")
    p_del = sub.add_parser("delete"); p_del.add_argument("job"); p_del.add_argument("--yes")
    args = parser.parse_args(argv)
    try:
        if args.command == "new":
            print(f"Created job folder: {new_job(args.client, args.root)}")
        elif args.command == "add":
            print(f"Copied {len(add_files(args.job, args.files))} file(s) into input/.")
        elif args.command == "check":
            problems = check_job(args.job)
            print("\n".join(problems) if problems else "OK: all input files match job.json.")
            return 1 if problems else 0
        elif args.command == "list":
            jobs = list_jobs(args.root)
            for path, data in jobs:
                print(f"{path.name} | {data['client']} | {data['created']} | {len(data['files'])} file(s)")
            if not jobs:
                print("No jobs found.")
        elif args.command == "delete":
            delete_job(args.job, confirm_name=args.yes)
    except (CleanerError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
