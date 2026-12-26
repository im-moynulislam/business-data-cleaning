"""The built-in sales type and its revenue figures."""

import openpyxl


def test_sales_summary(clean):
    result = clean(["product", "quantity", "price"],
                   [["Pen", "2", "10"], ["Bag", "1", "500"], ["Pen", "x", "10"]],
                   {"product": {}, "quantity": {"type": "number"}, "price": {"type": "number"}},
                   summary="sales")
    summary = result["summary"].iloc[0]
    assert summary["Total Revenue"] == 520
    assert summary["Highest Revenue Product"] == "Bag"
    assert summary["Most Units Sold Product"] == "Pen"
    assert summary["Rows Left Out Of Revenue"] == 1


def test_client_total_price_is_not_overwritten(clean):
    result = clean(["product", "quantity", "price", "total_price"], [["Pen", "2", "10", "99"]],
                   {"product": {}, "quantity": {}, "price": {}}, summary="sales")
    row = result["cleaned"].iloc[0]
    assert row["total_price"] == "99" and row["calculated_total_price"] == 20


def test_all_files_are_written_with_prefix(clean):
    result = clean(["v"], [["ঢাকা"]], {"v": {}}, file_prefix="March Job")
    names = {p.name for p in result["folder"].iterdir()}
    assert names == {f"march_job_{n}" for n in
                     ["cleaned.csv", "review.csv", "errors.csv", "changes.csv", "summary.csv", "report.xlsx"]}
    assert "ঢাকা" in (result["folder"] / "march_job_cleaned.csv").read_text(encoding="utf-8-sig")


def test_excel_report_never_runs_client_formulas(clean):
    result = clean(["v"], [["=1+1"], ["a\x01b"]], {"v": {}})
    sheet = openpyxl.load_workbook(result["folder"] / "t_report.xlsx")["Cleaned"]
    assert sheet["B2"].data_type == "s" and sheet["B3"].value == "ab"
