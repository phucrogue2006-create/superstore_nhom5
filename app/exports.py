"""CSV and Excel (.xlsx) export utilities for tables, queries, and reports."""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
from typing import Any, Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side


def export_csv(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    """Return UTF-8 BOM CSV bytes so Microsoft Excel opens Vietnamese text cleanly."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(["" if v is None else v for v in row])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _clean_sheet_title(raw: str) -> str:
    cleaned = re.sub(r'[\\/*?:\[\]]+', "-", (raw or "Report")).strip("-")
    return (cleaned or "Report")[:31]


def export_xlsx(title: str, headers: Sequence[str], rows: Sequence[Sequence[Any]], subtitle: str = "") -> bytes:
    """Build a polished, print-ready Excel (.xlsx) workbook and return raw bytes."""
    wb = Workbook()
    ws = wb.active
    ws.title = _clean_sheet_title(title)

    # Row 1: Title, Row 2: Subtitle / timestamp, Row 3: Table Header
    ws.append([title])
    ws["A1"].font = Font(size=14, bold=True, color="0F172A")
    meta_line = subtitle or f"Superstore Nhóm 5 — Xuất lúc {dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ({len(rows)} dòng)"
    ws.append([meta_line])
    ws["A2"].font = Font(size=10, italic=True, color="64748B")
    ws.append(list(headers))

    header_fill = PatternFill(start_color="1D4ED8", end_color="1D4ED8", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    thin_side = Side(border_style="thin", color="E2E8F0")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=3, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = cell_border
    ws.row_dimensions[3].height = 24

    for r_offset, row in enumerate(rows, start=4):
        ws.append(list(row))
        is_even = (r_offset % 2) == 1
        for col_idx in range(1, len(headers) + 1):
            c = ws.cell(row=r_offset, column=col_idx)
            c.border = cell_border
            if is_even:
                c.fill = zebra_fill
            val = c.value
            if isinstance(val, float):
                c.number_format = "#,##0.00"
                c.alignment = Alignment(horizontal="right", vertical="center")
            elif isinstance(val, int) and not isinstance(val, bool):
                c.number_format = "#,##0"
                c.alignment = Alignment(horizontal="right", vertical="center")
            else:
                c.alignment = Alignment(vertical="center")

    ws.freeze_panes = "A4"

    for col_idx in range(1, len(headers) + 1):
        col_letter = ws.cell(row=3, column=col_idx).column_letter
        max_len = len(str(headers[col_idx - 1])) + 4
        for r_idx in range(4, min(len(rows) + 4, 250)):
            val = ws.cell(row=r_idx, column=col_idx).value
            if val is not None:
                max_len = max(max_len, min(len(str(val)) + 4, 52))
        ws.column_dimensions[col_letter].width = max(12, max_len)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
