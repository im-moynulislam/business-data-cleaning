"""Run a Shopify update job in a private RowMend job folder with gated --approve delivery.

Reuses cleaner.jobs and cleaner.crm_delivery patterns without modifying them."""

import contextlib
import json
import shutil

from cleaner.crm_delivery import MARKER, clear_delivery, clear_marker
from cleaner.errors import CleanerError
from cleaner.io.writers import new_run_folder
from cleaner.jobs import _load_job, _sha256, check_job
from cleaner.shopify.client_report import build_shopify_client_report
from cleaner.shopify.export_read import read_export
from cleaner.shopify.match import match_prices
from cleaner.shopify.report import (
    write_differences, write_held_changes, write_rejected, write_skipped, write_summary,
)
from cleaner.shopify.safe_errors import no_cell_values
from cleaner.shopify.safety import DEFAULT_MAX_CHANGE, apply_safety, parse_max_change, read_approvals
from cleaner.shopify.stock import (
    match_stock, merge_stock_into_match, parse_in_stock_quantity, read_supplier_stock,
)
from cleaner.shopify.supplier_read import read_supplier
from cleaner.shopify.supplier_settings import load_supplier_settings, parse_header_row
from cleaner.shopify.update_file import write_price_update, write_stock_update

SHOPIFY_DELIVERABLES = (
    "price_update.csv", "stock_update.csv", "differences.csv", "rejected.csv",
    "held_changes.csv", "skipped_rows.csv", "summary.txt", "client_report.html",
)


def _clear_shopify_delivery(job_dir):
    clear_delivery(job_dir)
    deliver_dir = job_dir / "deliver"
    if not deliver_dir.is_dir():
        return
    try:
        for name in SHOPIFY_DELIVERABLES:
            (deliver_dir / name).unlink(missing_ok=True)
    except OSError as exc:
        raise CleanerError(
            "deliver/ holds files of an earlier delivery that could not be removed. "
            "Close Excel and any program using these files, then try again."
        ) from exc


def _resolve_input(job_dir, job, filename):
    input_dir = (job_dir / "input").resolve()
    target = (input_dir / filename).resolve()
    if target.parent != input_dir or not target.is_file():
        raise CleanerError(f"Requested input file not found in input/: {filename}")
    if filename not in {entry.get("name") for entry in job["files"]}:
        raise CleanerError("The input file was not added with 'jobs add', so it cannot be verified.")
    return target


def _write_shopify_marker(job_dir, run_dir, files):
    data = {
        "run": run_dir.resolve().relative_to(job_dir.resolve()).as_posix(),
        "target": "shopify",
        "files": {p.name: _sha256(p) for p in files},
        "inputs": _load_job(job_dir)[1]["files"],
    }
    (job_dir / "output" / MARKER).write_text(json.dumps(data, indent=2), encoding="utf-8")


def run_shopify_job(job_folder, export_name, supplier_name, supplier_settings_file,
                    max_change=DEFAULT_MAX_CHANGE, approvals_file=None, overrides=None):
    """Run every Shopify update step inside a job folder; print OK/FAILED with counts only."""
    step = ["verify_inputs"]
    try:
        return _run_steps(
            step, job_folder, export_name, supplier_name, supplier_settings_file,
            max_change, approvals_file, overrides or {},
        )
    except Exception:
        print(f"{step[0]}: FAILED")
        raise


def _run_steps(step, job_folder, export_name, supplier_name, supplier_settings_file,
               max_change, approvals_file, overrides):
    job_dir, job = _load_job(job_folder)
    clear_marker(job_dir)
    _clear_shopify_delivery(job_dir)

    problems = check_job(job_dir)
    if problems:
        print(f"verify_inputs: FAILED ({len(problems)} problem(s))")
        return 1
    print("verify_inputs: OK")

    step[0] = "select_inputs"
    export_path = _resolve_input(job_dir, job, export_name)
    supplier_path = _resolve_input(job_dir, job, supplier_name)
    print("select_inputs: OK (2 files)")

    step[0] = "load_settings"
    loaded = load_supplier_settings(supplier_settings_file)
    sku_col = overrides.get("sku_column") or loaded.get("sku_column")
    price_col = overrides.get("price_column") or loaded.get("price_column")
    if not sku_col or not price_col:
        raise CleanerError("Both sku_column and price_column are required in supplier settings.")
    stock_col = overrides.get("stock_column") if overrides.get("stock_column") is not None else loaded.get("stock_column")
    sheet = overrides.get("sheet") if overrides.get("sheet") is not None else loaded.get("sheet")
    header_row = parse_header_row(
        overrides.get("header_row") if overrides.get("header_row") is not None else loaded.get("header_row", "auto")
    )
    plus_min = overrides.get("plus_means_minimum") if overrides.get("plus_means_minimum") is not None else bool(loaded.get("plus_means_minimum", False))
    in_stock_qty = parse_in_stock_quantity(overrides["in_stock_quantity"]) if overrides.get("in_stock_quantity") is not None else loaded.get("in_stock_quantity")
    max_change_val = parse_max_change(max_change)
    with no_cell_values("approvals file"):
        approvals = read_approvals(approvals_file) if approvals_file else None
    print("load_settings: OK")

    step[0] = "read_export"
    with no_cell_values("Shopify export"):
        export = read_export(export_path)
    print(f"read_export: OK (variants={len(export.variants)}, problems={len(export.problems)})")

    step[0] = "read_supplier"
    supplier = read_supplier(
        supplier_path, sku_col, price_col, sheet=sheet, header_row=header_row,
        expected_columns=loaded.get("columns"),
    )
    print(f"read_supplier: OK (accepted={len(supplier.accepted)}, rejected={len(supplier.rejected)}, skipped={len(supplier.skipped)})")

    step[0] = "match_and_safety"
    result = apply_safety(match_prices(export, supplier, sku_col), export, max_change=max_change_val, approvals=approvals)
    stock_data, stock_match = None, None
    if stock_col:
        stock_data = read_supplier_stock(
            supplier_path, sku_col, stock_col, plus_means_minimum=plus_min, in_stock_quantity=in_stock_qty,
            sheet=sheet, header_row=header_row, expected_columns=loaded.get("columns"), price_column=price_col,
        )
        stock_match = match_stock(export, stock_data, sku_col)
        result = merge_stock_into_match(result, stock_match)
    c = result.counts
    print(
        f"match_and_safety: OK (changed={c.get('changed', 0)}, held={c.get('held', 0)}, "
        f"approved={result.approved_count}, blocked={c.get('blocked', 0)}, new={c.get('new', 0)}, missing={c.get('missing', 0)})"
    )

    step[0] = "write_files"
    run_dir = new_run_folder(job_dir / "output", "shopify")
    price_file = write_price_update(run_dir / "price_update.csv", export, result)
    stock_file = write_stock_update(run_dir / "stock_update.csv", export, stock_match) if stock_match is not None else None
    stock_rejected = len(stock_data.rejected) if stock_data is not None else 0
    written = [p for p in (price_file, stock_file) if p is not None]
    written += [
        write_differences(run_dir / "differences.csv", result, include_stock=stock_match is not None),
        write_held_changes(run_dir / "held_changes.csv", result),
        write_rejected(run_dir / "rejected.csv", supplier, stock_data=stock_data),
        write_skipped(run_dir / "skipped_rows.csv", supplier),
        write_summary(run_dir / "summary.txt", result, supplier, price_file, stock_match, stock_file, stock_rejected),
    ]
    print(f"write_files: OK ({len(written)} file(s))")

    step[0] = "client_report"
    report_path = build_shopify_client_report(
        run_dir / "client_report.html", result, supplier, client_name=job["client"],
        updated_file=price_file, stock_match=stock_match, stock_file=stock_file, stock_rejected=stock_rejected,
    )
    written.append(report_path)
    print("client_report: OK (1 file)")
    _write_shopify_marker(job_dir, run_dir, written)
    return 0


def approve_shopify_job(job_folder):
    """Copy deliverables from the last successful Shopify run into deliver/."""
    job_dir, job = _load_job(job_folder)
    _clear_shopify_delivery(job_dir)
    try:
        data = json.loads((job_dir / "output" / MARKER).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CleanerError("The last run did not finish successfully. Run the job first.") from exc
    if data.get("target") != "shopify":
        raise CleanerError("The last run was not a Shopify job. Run the Shopify job first.")
    if check_job(job_dir) or data.get("inputs") != job["files"]:
        raise CleanerError("Input files changed or were added after the last run. Run the job again.")
    run_dir = job_dir / data["run"]
    sources = [run_dir / name for name in data["files"]]
    if any(not p.is_file() or _sha256(p) != data["files"][p.name] for p in sources):
        raise CleanerError("A run file was changed or removed after the job. Run the job again.")
    deliver_dir = job_dir / "deliver"
    deliver_dir.mkdir(exist_ok=True)
    try:
        for src in sources:
            shutil.copy2(src, deliver_dir / src.name)
    except OSError as exc:
        for name in SHOPIFY_DELIVERABLES:
            with contextlib.suppress(OSError):
                (deliver_dir / name).unlink(missing_ok=True)
        raise CleanerError("deliver/ could not be filled. Close Excel and run --approve again.") from exc
    print(f"deliver: OK ({len(sources)} file(s) copied)")
    return len(sources)
