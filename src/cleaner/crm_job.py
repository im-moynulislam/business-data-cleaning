"""Run a full RowMend CRM job in one command, with gated delivery via --approve.

Usage:
    python -m cleaner.crm_job <job_folder> --client NAME --target hubspot|salesforce
        [--records contacts|companies] [--map FILE] [--file NAME] [--country NAME]
    python -m cleaner.crm_job <job_folder> --approve
"""

import argparse, json, sys
from pathlib import Path

from cleaner.check_run import check_run
from cleaner.checks.merge import permission_columns
from cleaner.client_report import build_client_report
from cleaner.crm_delivery import approve_job, clear_delivery, clear_marker, warn_other_name, write_marker
from cleaner.errors import CleanerError
from cleaner.export_salesforce import disputed_columns, print_salesforce
from cleaner.exports import (DEFAULT_MAPS, RECORD_TYPES, check_country, export_run, map_command,
                             nothing_exported, print_skips)
from cleaner.jobs import _load_job, check_job
from cleaner.merge_map import build_merge_map
from cleaner.merge_review import build_merge_review
from cleaner.pipeline import clean_file
from cleaner.settings.load import load_client, safe_client_name

CSV_ENCODING = "utf-8-sig"
# Error texts after these words can list cells of the input (a file without a header row).
HIDE_AFTER = ("Columns in the file:", "more than once:")


def _select_input_file(job_dir, filename=None):
    """Return the single input file from job_dir/input/, or the requested --file."""
    input_dir = job_dir / "input"
    if not input_dir.is_dir():
        raise CleanerError("Job folder is missing input/.")
    if filename:
        target = (input_dir / filename).resolve()
        if target.parent != input_dir.resolve() or not target.is_file():
            raise CleanerError(f"Requested input file not found in input/: {filename}")
        return target
    files = sorted(p for p in input_dir.iterdir()
                   if p.is_file() and not p.name.startswith("~$"))  # Excel lock files
    if len(files) != 1:
        raise CleanerError(f"Expected 1 file in input/, found {len(files)}. Use --file to pick one.")
    return files[0]


def _load_custom_map(map_file):
    """Load an optional JSON column mapping file for CRM export."""
    if not map_file:
        return None
    try:
        data = json.loads(Path(map_file).read_text(encoding=CSV_ENCODING))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CleanerError(f"Could not read --map file: {exc}") from exc
    if not isinstance(data, dict):
        raise CleanerError("--map must be a JSON object.")
    return data


def _no_values(text):
    for mark in HIDE_AFTER:
        if mark in text:
            text = text.split(mark)[0].rstrip() + " (not shown: check the header row of the input file)"
    return text


def _print_files(run_folder, merge_path, merge_count, export_paths, skipped_path, report_path):
    """Say what each file is and where it is (full paths, no client values)."""
    review = next(p for p in run_folder.glob("*_review.csv") if p.name != "merge_review.csv")
    print("\nYour files (do not save over the CSV files in Excel):")
    print(f"  Run folder: {run_folder.resolve()}")
    print(f"  Rows to review: {review.resolve()}")
    print(f"  Merges to check: {Path(merge_path).resolve() if merge_count else 'no merges, nothing to check'}")
    for path in export_paths:
        print(f"  CRM import file: {Path(path).resolve()}")
    print(f"  Rows left out of the import: {Path(skipped_path).resolve()}")
    print(f"  Client report: {Path(report_path).resolve()}")


def run_crm_job(job_folder, client_name, target, map_file=None, filename=None, records="contacts",
                country=None):
    """Run every step; a step that raises is named as FAILED."""
    step = ["verify_inputs"]
    try:
        return _run_steps(step, job_folder, client_name, target, map_file, filename, records, country)
    except Exception:
        print(f"{step[0]}: FAILED")
        raise


def _run_steps(step, job_folder, client_name, target, map_file, filename, records, country):
    """Execute verify -> clean -> check -> merge_review -> export -> client_report."""
    job_dir, job = _load_job(job_folder)
    clear_marker(job_dir)  # an unfinished run must never be approvable
    clear_delivery(job_dir)  # nor may the files of an earlier run be sent in its place
    if target not in DEFAULT_MAPS:
        raise CleanerError(f"Unknown target '{target}'. Choose 'hubspot' or 'salesforce'.")
    check_country(target, country)
    problems = check_job(job_dir)
    if problems:
        print(f"verify_inputs: FAILED ({len(problems)} problem(s))")
        return 1
    print("verify_inputs: OK")

    step[0] = "select_input"
    input_file = _select_input_file(job_dir, filename)
    if input_file.name not in {entry.get("name") for entry in job["files"]}:
        raise CleanerError("The input file was not added with 'jobs add', so it cannot be verified.")
    print("select_input: OK (1 file)")

    step[0] = "clean_file"
    settings = load_client(client_name)
    custom_map = _load_custom_map(map_file)
    warn_other_name(job, client_name)
    label = safe_client_name(job["client"])  # file names and the report carry the job's own client
    result = clean_file(input_file, settings, label, output_folder=job_dir / "output")
    run_folder = Path(result["folder"])
    c_n = len(result.get("cleaned", ()))
    r_n = len(result.get("review", ()))
    e_n = len(result.get("errors", ()))
    print(f"clean_file: OK (cleaned={c_n}, review={r_n}, errors={e_n})")

    step[0] = "check_run"
    check_problems = check_run(input_file, settings, run_folder)
    if check_problems:
        print(f"check_run: FAILED ({len(check_problems)} problem(s))")
        return 1
    print("check_run: OK (0 problems)")

    step[0] = "merge_review"
    merge_path, group_count, row_count = build_merge_review(run_folder)
    print(f"merge_review: OK (groups={group_count}, rows={row_count})")

    step[0] = "merge_map"
    _, map_count = build_merge_map(run_folder)
    print(f"merge_map: OK (rows={map_count})")

    step[0] = "export"
    command = map_command(run_folder, target, records, job_dir)
    next_step = f"Next, make a column map, check it, then run this job again with --map:\n  {command}"
    try:
        exp = export_run(run_folder, target, custom_map, records, country, disputed_columns(settings),
                         permission_columns(settings))
    except CleanerError:
        print(next_step)
        raise
    print_salesforce(exp)
    print_skips(exp, command)
    if exp["dropped_columns"]:
        print(f"Columns left out of the export (not mapped): {len(exp['dropped_columns'])}")
    if nothing_exported(exp):
        print(f"export: FAILED (exported=0, skipped={exp['skipped']}). Nothing can be approved.")
        print(next_step)
        return 1
    print(f"export: OK (exported={exp['exported']}, skipped={exp['skipped']})")

    step[0] = "client_report"
    report_path = build_client_report(run_folder, client_name=label)
    print("client_report: OK (1 file)")
    write_marker(job_dir, run_folder, target, client_name)
    _print_files(run_folder, merge_path, group_count, exp["export_paths"], exp["skipped_path"], report_path)
    return 0


def main(argv=None):
    """CLI entry point: print each step as OK or FAILED with counts only."""
    parser = argparse.ArgumentParser(description="Run a whole RowMend CRM job or approve delivery.")
    parser.add_argument("job_folder", help="Path to the client job folder.")
    parser.add_argument("--client", help="Client settings name in clients/<name>.json.")
    parser.add_argument("--target", choices=sorted(DEFAULT_MAPS), help="CRM export target.")
    parser.add_argument("--map", dest="map_file", help="Optional JSON column map override.")
    parser.add_argument("--records", default="contacts", choices=RECORD_TYPES,
                        help="'companies' for lists of organisations without person names.")
    parser.add_argument("--file", dest="filename", help="Input filename inside input/ when several exist.")
    parser.add_argument("--country", help="Salesforce only: YOUR country name for rows that have none.")
    parser.add_argument("--approve", action="store_true", help="Copy approved files into deliver/.")
    args = parser.parse_args(argv)
    try:
        if args.approve:
            approve_job(args.job_folder)
            print(f"Files to send are in: {Path(args.job_folder).expanduser().resolve() / 'deliver'}")
            return 0
        if not args.client or not args.target:
            parser.error("--client and --target are required unless using --approve.")
        return run_crm_job(args.job_folder, args.client, args.target, args.map_file, args.filename,
                           args.records, args.country)
    except (CleanerError, OSError) as exc:
        print(f"FAILED: {_no_values(str(exc))}", file=sys.stderr)
        return 1
    except Exception as exc:  # the text of an unexpected error could hold client values
        print(f"FAILED: unexpected error ({type(exc).__name__}). Nothing can be approved.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
