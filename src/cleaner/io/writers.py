"""Creating the run folder and the Excel report."""

from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill


def new_run_folder(output_folder, label):
    parent = Path(output_folder) / label
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    number = 1
    while True:
        folder = parent / (stamp if number == 1 else f"{stamp}_{number}")
        try:
            folder.mkdir(parents=True)
            return folder
        except FileExistsError:
            number += 1


def _is_text(series):
    return series.dtype == object or pd.api.types.is_string_dtype(series)


def _clean_text(table):
    """Characters Excel cannot hold are removed (only columns that have such text are touched)."""
    safe = table.copy()
    for column in safe.columns:
        if _is_text(safe[column]):
            has = safe[column].map(lambda v: isinstance(v, str) and ILLEGAL_CHARACTERS_RE.search(v) is not None)
            if has.any():
                safe[column] = safe[column].map(lambda v: ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v)
    return safe


def write_excel_report(path, sheets, note=None):
    """note: optional text shown in bold above the table on the first sheet."""
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for title, table in sheets.items():
            safe = _clean_text(table)
            safe.to_excel(writer, sheet_name=title, index=False)
            ws = writer.sheets[title]
            ws.freeze_panes = "A2"
            for position, column in enumerate(safe.columns, start=1):
                values = safe[column]
                if _is_text(values):
                    # client text starting with "=" stays text, not a formula
                    for row in [i for i, v in enumerate(values) if isinstance(v, str) and v.startswith("=")]:
                        ws.cell(row=row + 2, column=position).data_type = "s"
                head = values.iloc[:499]
                width = max([len(str(column))] + [len(str(v) if not pd.isna(v) and v else "") for v in head])
                ws.column_dimensions[ws.cell(row=1, column=position).column_letter].width = min(width + 3, 60)
        if note:
            ws = writer.sheets[next(iter(sheets))]
            ws.insert_rows(1, 2)
            last = max(ws.max_column, 6)
            ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last)
            cell = ws["A1"]
            cell.value = "Important: " + ILLEGAL_CHARACTERS_RE.sub("", note)
            cell.data_type = "s"
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", start_color="FFF2CC")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            ws.row_dimensions[1].height = 45
            ws.freeze_panes = "A4"
