"""App runtime: a query exports as a formatted Excel file (stdlib only) that Excel readers open."""
import io

import openpyxl

from app_studio.runtime.server import xlsx_bytes


def test_xlsx_opens_with_header_style_numbers_and_filter():
    cols = ["系统部", "人月", "占比"]
    rows = [{"系统部": "系统部A", "人月": 1234, "占比": 0.4567}, {"系统部": "系统部B", "人月": 98, "占比": None}]
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes(cols, rows, "人力")))
    ws = wb.active
    assert ws.title == "人力"
    assert [c.value for c in ws[1]] == cols
    assert ws["A1"].font.b and ws.freeze_panes == "A2" and ws.auto_filter.ref == "A1:C3"
    assert ws["B2"].value == 1234 and ws["B2"].number_format == "#,##0"
    assert abs(ws["C2"].value - 0.4567) < 1e-9 and ws["C2"].number_format == "#,##0.00"
    assert ws["C3"].value is None
