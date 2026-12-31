"""Copy the files of the last successful CRM job into deliver/, after the owner's checks."""

import contextlib, json, re, shutil
from pathlib import Path

import pandas as pd

from cleaner.errors import CleanerError
from cleaner.jobs import _load_job, _sha256
from cleaner.merge_review import OUTPUT_NAME
from cleaner.settings.load import safe_client_name

MARKER = "last_run.json"
PATTERNS = ("*_cleaned.csv", "*_review.csv", "*_errors.csv", "*_changes.csv",
            "merge_map.csv", "export_*.csv", "client_report.html")


def _deliverables(folder):
    """Files that may go to the client. merge_review.csv is internal."""
    return sorted(p for pattern in PATTERNS for p in folder.glob(pattern)
                  if p.is_file() and p.name != OUTPUT_NAME)


def clear_marker(job_dir):
    (job_dir / "output" / MARKER).unlink(missing_ok=True)


def clear_delivery(job_dir):
    """Empty deliver/ of run files, so that an earlier delivery can never be sent by mistake."""
    try:
        for old in _deliverables(job_dir / "deliver"):
            old.unlink()
    except OSError as exc:
        raise CleanerError("deliver/ holds files of an earlier delivery that could not be removed. Send nothing "
                           "from it. Close Excel and any program using these files, then try again.") from exc


def warn_other_name(job, settings_name):
    """The job belongs to one client: say so loudly when another client's settings were used."""
    if settings_name and safe_client_name(job["client"]) != safe_client_name(settings_name):
        print(f"WARNING: this job was made for '{job['client']}' but the settings used are "
              f"'{settings_name}'. Check that these are the right settings before you send anything.")


def write_marker(job_dir, run_dir, target, settings_name=None):
    """Remember which run passed every step, and the fingerprint of each file."""
    data = {"run": Path(run_dir).resolve().relative_to(job_dir.resolve()).as_posix(), "target": target,
            "files": {p.name: _sha256(p) for p in _deliverables(Path(run_dir))},
            "inputs": _load_job(job_dir)[1]["files"], "settings": settings_name}
    (job_dir / "output" / MARKER).write_text(json.dumps(data, indent=2), encoding="utf-8")


def _check_merge_decisions(run_dir):
    """Every merge row must say 'correct'. Returns the number of rows checked."""
    path = run_dir / OUTPUT_NAME
    if not path.is_file():
        raise CleanerError(f"Missing {OUTPUT_NAME}. Run the job again.")
    try:
        table = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except (UnicodeDecodeError, pd.errors.ParserError) as exc:
        raise CleanerError(f"Cannot read {OUTPUT_NAME}. Save it as 'CSV UTF-8'.") from exc
    if not {"group", "role", "_source_row", "decision"} <= set(table.columns):
        raise CleanerError(f"{OUTPUT_NAME} lost its columns. Save it as a comma-separated CSV UTF-8.")
    errors = pd.read_csv(next(run_dir.glob("*_errors.csv")), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    merged = {row for row, why in zip(errors["_source_row"], errors["_error_reason"])
              if re.search(r"Merged into row \d+", why)}
    lost = merged - set(table.loc[table["role"].str.strip() == "removed", "_source_row"].str.strip())
    if lost:
        raise CleanerError(f"Approve refused: {len(lost)} merge rows are missing from {OUTPUT_NAME}. "
                           "Mark a bad merge 'wrong' instead of deleting it. Run the job again.")
    rows = table[table["group"].str.strip() != ""]
    bad = sum(rows["decision"].str.strip().str.casefold() != "correct")
    if bad:
        raise CleanerError(f"Approve refused: {bad} row(s) in {OUTPUT_NAME} have an empty or 'wrong' "
                           "decision (each row must say correct).")
    return len(rows)


def _has_data_row(path):
    """True if an export file has at least one row below its header."""
    try:
        return not pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig", nrows=1).empty
    except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError):
        return False


def approve_job(job_folder):
    """Fill deliver/ from the last successful run; never copies job.json or input files."""
    job_dir, job = _load_job(job_folder)
    clear_delivery(job_dir)  # whatever happens next, no earlier delivery stays behind
    try:
        data = json.loads((job_dir / "output" / MARKER).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CleanerError("The last run did not finish successfully. Run the job first.") from exc
    if data.get("inputs") != job["files"]:
        raise CleanerError("A file was added to the job after the last run. Run the job again.")
    warn_other_name(job, data.get("settings"))
    run_dir = job_dir / data["run"]
    sources = [run_dir / name for name in data["files"]]
    if any(not p.is_file() or _sha256(p) != data["files"][p.name] for p in sources):
        raise CleanerError("A run file was changed or removed after the job. Run the job again.")
    export_name = re.compile(rf"export_{re.escape(str(data.get('target')))}(_part\d+)?\.csv")
    if not any(_has_data_row(p) for p in sources if export_name.fullmatch(p.name)):
        raise CleanerError("Approve refused: the export files hold no data row. Run the job again.")
    checked = _check_merge_decisions(run_dir)
    print(f"merge_review_check: OK ({checked} row(s) approved)")

    deliver_dir = job_dir / "deliver"
    deliver_dir.mkdir(exist_ok=True)
    try:
        for source in sources:
            shutil.copy2(source, deliver_dir / source.name)
    except OSError as exc:  # usually a file that is open in Excel: leave no half delivery behind
        for partial in _deliverables(deliver_dir):
            with contextlib.suppress(OSError):
                partial.unlink()
        raise CleanerError("deliver/ could not be filled. Send nothing from it. Close Excel and any program "
                           "using these files, then run --approve again.") from exc
    print(f"deliver: OK ({len(sources)} file(s) copied)")
    return len(sources)
