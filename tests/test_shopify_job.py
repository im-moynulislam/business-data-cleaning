"""Shopify job folder flow, approval gating, client report and CLI compatibility. All data is made up."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from cleaner.errors import CleanerError
from cleaner.jobs import add_files, new_job
from cleaner.shopify.client_report import build_shopify_client_report
from cleaner.shopify.job import approve_shopify_job, run_shopify_job
from cleaner.shopify.match import MatchResult
from cleaner.shopify.supplier_read import SupplierData
from cleaner.shopify.supplier_settings import save_supplier_settings

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples" / "shopify" / "export_before.csv"


def write_csv(tmp_path, name, *lines):
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def setup_job(tmp_path, supplier_lines, settings_extra=None):
    job_dir = new_job("Demo Shop", root=tmp_path / "jobs")
    sup_path = write_csv(tmp_path, "supplier.csv", *supplier_lines)
    add_files(job_dir, [SAMPLE, sup_path])
    settings = {"sku_column": "Code", "price_column": "Price"}
    if settings_extra:
        settings.update(settings_extra)
    settings_path = save_supplier_settings(tmp_path / "sup.json", settings)
    return job_dir, settings_path


def test_full_run_then_approve(tmp_path, capsys):
    job_dir, settings_path = setup_job(
        tmp_path, ["Code,Title,Price", "DTS-M,Secret Shirt Title,13.00"],
    )
    code = run_shopify_job(job_dir, SAMPLE.name, "supplier.csv", settings_path)
    assert code == 0
    out = capsys.readouterr().out
    assert "OK" in out
    assert "DTS-M" not in out
    assert "Secret Shirt Title" not in out
    assert not (job_dir / "deliver" / "price_update.csv").exists()

    count = approve_shopify_job(job_dir)
    assert count >= 4
    deliver = job_dir / "deliver"
    assert (deliver / "price_update.csv").exists()
    assert (deliver / "differences.csv").exists()
    assert (deliver / "rejected.csv").exists()
    assert (deliver / "held_changes.csv").exists()
    assert (deliver / "client_report.html").exists()

    report_html = (deliver / "client_report.html").read_text(encoding="utf-8")
    assert "DTS-M" not in report_html
    assert "Secret Shirt Title" not in report_html
    assert "Demo Cotton T-Shirt" not in report_html
    assert "Overwrite products with matching handles" in report_html
    assert "deliver: OK" in capsys.readouterr().out


def test_approve_without_run_refused(tmp_path):
    job_dir, _ = setup_job(tmp_path, ["Code,Price", "DTS-M,13.00"])
    with pytest.raises(CleanerError):
        approve_shopify_job(job_dir)


def test_changed_input_after_run_refuses_approve(tmp_path):
    job_dir, settings_path = setup_job(tmp_path, ["Code,Price", "DTS-M,13.00"])
    assert run_shopify_job(job_dir, SAMPLE.name, "supplier.csv", settings_path) == 0

    # Tamper with an input file after the run.
    sup_in_job = job_dir / "input" / "supplier.csv"
    sup_in_job.write_text("Code,Price\nDTS-M,19.00\n", encoding="utf-8")

    with pytest.raises(CleanerError):
        approve_shopify_job(job_dir)
    assert not (job_dir / "deliver" / "price_update.csv").exists()


def test_failed_run_clears_earlier_approval_and_delivery(tmp_path):
    job_dir, settings_path = setup_job(tmp_path, ["Code,Price", "DTS-M,13.00"])
    assert run_shopify_job(job_dir, SAMPLE.name, "supplier.csv", settings_path) == 0
    approve_shopify_job(job_dir)
    assert (job_dir / "deliver" / "price_update.csv").exists()

    # Now tamper with an input so the next run fails.
    (job_dir / "input" / "supplier.csv").write_text("Code,Price\nDTS-M,14.00\n", encoding="utf-8")
    assert run_shopify_job(job_dir, SAMPLE.name, "supplier.csv", settings_path) == 1
    assert not (job_dir / "deliver" / "price_update.csv").exists()
    with pytest.raises(CleanerError):
        approve_shopify_job(job_dir)


def test_client_report_escapes_text_and_has_no_product_data(tmp_path):
    match = MatchResult(
        [], {}, set(),
        {"changed": 2, "held": 1, "same": 3, "new": 0, "missing": 1, "blocked": 0},
        held=[], approved_count=0, stale_approvals=0,
    )
    supplier = SupplierData([], [], [], [])
    path = build_shopify_client_report(
        tmp_path / "client_report.html",
        match, supplier, client_name="<Script>Demo & Co</Script>",
    )
    html_text = path.read_text(encoding="utf-8")
    assert "<Script>" not in html_text
    assert "&lt;Script&gt;Demo &amp; Co&lt;/Script&gt;" in html_text
    assert "10 products" in html_text.lower()
    assert "overwrite products with matching handles" in html_text.lower()


def test_commands_without_job_still_work(tmp_path):
    sup_path = write_csv(tmp_path, "sup.csv", "Code,Price", "DTS-M,13.00")
    out_dir = tmp_path / "out"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    proc = subprocess.run(
        [
            sys.executable, "-m", "cleaner.shopify",
            "--export", str(SAMPLE),
            "--supplier", str(sup_path),
            "--sku-column", "Code",
            "--price-column", "Price",
            "--out", str(out_dir),
        ],
        capture_output=True, text=True, env=env,
    )
    assert proc.returncode == 0, proc.stderr
    assert "Changed: 1" in proc.stdout
    folder = next(p for p in (out_dir / "shopify").iterdir() if p.is_dir())
    assert (folder / "price_update.csv").exists()
