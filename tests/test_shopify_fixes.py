"""Regression tests for problems found in review of the Shopify update. All data is made up."""

import csv
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from cleaner.errors import CleanerError
from cleaner.io.writers import new_run_folder
from cleaner.shopify.__main__ import main
from cleaner.shopify.export_read import read_export
from cleaner.shopify.stock import match_stock, read_supplier_stock
from cleaner.shopify.supplier_settings import check_expected_columns, load_supplier_settings
from cleaner.shopify.update_file import write_price_update

HEADER = ("Handle,Title,Option1 Name,Option1 Value,Variant SKU,"
          "Variant Inventory Tracker,Variant Inventory Qty,Variant Price")


def write_csv(tmp_path, name, *lines):
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run(tmp_path, export_lines, supplier_lines, *extra, out="out"):
    export = write_csv(tmp_path, "export.csv", *export_lines)
    supplier = write_csv(tmp_path, "supplier.csv", *supplier_lines)
    code = main(["--export", str(export), "--supplier", str(supplier), "--sku-column", "Code",
                 "--price-column", "Price", "--out", str(tmp_path / out), *extra])
    folders = sorted((tmp_path / out / "shopify").iterdir()) if code == 0 else []
    return code, folders[0] if folders else None


def rows(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def test_scientific_sku_holds_product_out_of_stock_file(tmp_path):
    export = read_export(write_csv(
        tmp_path, "export.csv", HEADER,
        "a,A,Size,S,A-S,shopify,5,10.00", "a,,,M,2E+12,shopify,5,10.00"))
    supplier = write_csv(tmp_path, "supplier.csv", "Code,Qty", "A-S,9")
    result = match_stock(export, read_supplier_stock(supplier, "Code", "Qty"), "Code")
    assert result.changed_handles == set()
    assert {r["stock_status"] for r in result.rows_by_row.values()} == {"blocked"}


def test_differences_says_why_stock_is_blocked(tmp_path):
    code, folder = run(tmp_path, [HEADER, "a,A,Size,S,A-S,shopify,5,10.00"],
                       ["Code,Price,Qty", "A-S,10,10+"], "--stock-column", "Qty")
    assert code == 0
    assert "--plus-means-minimum" in rows(folder / "differences.csv")[0]["reason"]


def test_supplier_only_sku_with_stock_only_has_status_new(tmp_path):
    code, folder = run(tmp_path, [HEADER, "a,A,Size,S,A-S,shopify,5,10.00"],
                       ["Code,Price,Qty", "ONLY-SUP,bad,4"], "--stock-column", "Qty")
    assert code == 0
    line = next(r for r in rows(folder / "differences.csv") if r["sku"] == "ONLY-SUP")
    assert line["status"] == "new"
    assert "New (supplier only): 1" in (folder / "summary.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("sku", ["-AB1", "=AB1", "+AB1", "@AB1"])
def test_approval_works_for_sku_escaped_in_held_file(tmp_path, sku):
    export = [HEADER, f"a,A,Size,S,{sku},shopify,5,10.00"]
    supplier = ["Code,Price", f"{sku},20"]
    _, first = run(tmp_path, export, supplier)
    held = (first / "held_changes.csv").read_text(encoding="utf-8-sig")
    approvals = write_csv(tmp_path, "approvals.csv", *held.replace("\n,", "\nyes,").splitlines())
    _, second = run(tmp_path, export, supplier, "--approvals", str(approvals), out="out2")
    assert "Approved: 1" in (second / "summary.txt").read_text(encoding="utf-8")
    assert rows(second / "price_update.csv")[0]["Variant SKU"] == sku


def test_settings_file_with_bom_is_read(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"sku_column": "Code"}', encoding="utf-8-sig")
    assert load_supplier_settings(path) == {"sku_column": "Code"}


@pytest.mark.parametrize("content", [b'{"sheet": 5}', b'{"sku_column": ["Code"]}', b"\xff\xfe\x00"])
def test_bad_settings_file_is_a_plain_error(tmp_path, content):
    path = tmp_path / "settings.json"
    path.write_bytes(content)
    with pytest.raises(CleanerError):
        load_supplier_settings(path)


def test_column_order_alone_does_not_stop_the_run():
    check_expected_columns(["Price", "Code"], ["Code", "Price"])


@pytest.mark.parametrize("which", ["--export", "--approvals"])
def test_reader_errors_never_show_cell_values(tmp_path, capsys, which):
    bad = write_csv(tmp_path, "bad.csv", "SECRETVAL,SECRETVAL", "1,2")
    good = write_csv(tmp_path, "export.csv", HEADER, "a,A,Size,S,A-S,shopify,5,10.00")
    supplier = write_csv(tmp_path, "supplier.csv", "Code,Price", "A-S,11")
    args = ["--export", str(good), "--supplier", str(supplier), "--sku-column", "Code",
            "--price-column", "Price", "--out", str(tmp_path / "out"), which, str(bad)]
    assert main(args) == 1
    shown = capsys.readouterr()
    assert "secretval" not in (shown.out + shown.err).lower()


def test_system_error_is_reported_without_traceback(tmp_path, capsys):
    (tmp_path / "out").write_text("a file, not a folder", encoding="utf-8")
    code, _ = run(tmp_path, [HEADER, "a,A,Size,S,A-S,shopify,5,10.00"], ["Code,Price", "A-S,11"])
    assert code == 1
    assert capsys.readouterr().err.startswith("Error:")


def test_approve_without_job_is_refused(capsys):
    assert main(["--approve"]) == 1
    assert "--job" in capsys.readouterr().err


def test_interrupted_write_leaves_no_update_file(tmp_path):
    export = read_export(write_csv(tmp_path, "export.csv", HEADER, "a,A,Size,S,A-S,shopify,5,10.00"))

    table = export.table.drop(columns=["Variant SKU"])  # the write fails after the header line
    path = tmp_path / "price_update.csv"
    result = SimpleNamespace(changed_handles={"a"}, changed_prices={})
    with pytest.raises(KeyError):
        write_price_update(path, export._replace(table=table), result)
    assert not path.exists()


def test_run_folder_under_a_file_fails_instead_of_looping(tmp_path, monkeypatch):
    """Windows says 'not found' (not 'not a directory') for a folder below a file."""
    real, calls = os.mkdir, []

    def windows_mkdir(path, *args, **kwargs):
        calls.append(path)
        assert len(calls) < 50, "new_run_folder is looping"
        if any(parent.is_file() for parent in Path(path).parents):
            raise FileNotFoundError(path)
        return real(path, *args, **kwargs)

    (tmp_path / "out").write_text("a file", encoding="utf-8")
    monkeypatch.setattr(os, "mkdir", windows_mkdir)
    with pytest.raises(OSError):
        new_run_folder(tmp_path / "out", "shopify")
