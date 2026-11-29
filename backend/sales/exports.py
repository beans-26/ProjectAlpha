"""Zero-dependency Excel (.xlsx) and PDF (.pdf) generators for sales reports."""

import io
import zipfile
from xml.sax.saxutils import escape


def _col_letter(idx):
    """Convert 1-based column index to Excel column letters (1 -> A, 27 -> AA)."""
    result = ""
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        result = chr(65 + rem) + result
    return result


def _sheet_xml(rows):
    """Build xl/worksheets/sheet1.xml from a list of row value lists."""
    lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
        "<sheetData>",
    ]
    for r_idx, row in enumerate(rows, start=1):
        lines.append(f'<row r="{r_idx}">')
        for c_idx, val in enumerate(row, start=1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                lines.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                text = escape(str(val if val is not None else ""))
                lines.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'
                )
        lines.append("</row>")
    lines.append("</sheetData>")
    lines.append("</worksheet>")
    return "".join(lines).encode("utf-8")


def build_sales_report_xlsx(report):
    """Generate a genuine .xlsx workbook bytes buffer for the given sales report dict."""
    period = report["period"]
    comp = report["comparison"]

    rows = [
        ["Hotdog ni Besh POS - Sales Report"],
        ["Primary Period", f"{period['start_date']} to {period['end_date']}"],
        ["Comparison Period", f"{comp['start_date']} to {comp['end_date']}"],
        [],
        ["Summary Metric", "Current Period", "Comparison Period", "Change", "Change (%)"],
        [
            "Total Sales (PHP)",
            period["total_sales"],
            comp["total_sales"],
            comp["sales_delta"],
            f"{comp['sales_delta_pct']}%",
        ],
        [
            "Completed Transactions",
            period["transactions_count"],
            comp["transactions_count"],
            comp["transactions_delta"],
            f"{comp['transactions_delta_pct']}%",
        ],
        [
            "Units Sold",
            period["units_sold"],
            comp["units_sold"],
            comp["units_delta"],
            f"{comp['units_delta_pct']}%",
        ],
        [
            "Average Ticket (PHP)",
            period["average_ticket"],
            comp["average_ticket"],
            round(period["average_ticket"] - comp["average_ticket"], 2),
            "",
        ],
        [],
        ["Payment Method Breakdown"],
        ["Method", "Transactions", "Total Sales (PHP)"],
    ]
    for pm in period["payment_breakdown"]:
        rows.append([pm["label"], pm["count"], pm["total"]])

    rows.append([])
    rows.append(["Daily Sales Breakdown"])
    rows.append(["Date", "Transactions", "Units Sold", "Total Sales (PHP)"])
    for day in period["daily_breakdown"]:
        rows.append([day["date"], day["transactions"], day["units_sold"], day["total_sales"]])

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    ).encode("utf-8")

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    ).encode("utf-8")

    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<sheets>"
        '<sheet name="Sales Report" sheetId="1" r:id="rId1"/>'
        "</sheets>"
        "</workbook>"
    ).encode("utf-8")

    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    ).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/worksheets/sheet1.xml", _sheet_xml(rows))
    return buf.getvalue()


def _pdf_escape(text):
    return (
        str(text)
        .encode("latin-1", errors="replace")
        .decode("latin-1")
        .replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
    )


def build_sales_report_pdf(report):
    """Generate a clean multi-page PDF 1.4 document bytes buffer for the given sales report."""
    period = report["period"]
    comp = report["comparison"]

    lines = [
        ("title", "Hotdog ni Besh POS - Sales Report"),
        ("sub", f"Primary Period: {period['start_date']} to {period['end_date']}"),
        ("sub", f"Comparison Period: {comp['start_date']} to {comp['end_date']}"),
        ("blank", ""),
        ("heading", "Period Comparison Summary"),
        ("body", f"Total Sales:       PHP {period['total_sales']:,.2f}   (Prev: PHP {comp['total_sales']:,.2f} | Delta: {comp['sales_delta']:+,.2f}, {comp['sales_delta_pct']:+.1f}%)"),
        ("body", f"Transactions:      {period['transactions_count']}   (Prev: {comp['transactions_count']} | Delta: {comp['transactions_delta']:+d}, {comp['transactions_delta_pct']:+.1f}%)"),
        ("body", f"Units Sold:        {period['units_sold']}   (Prev: {comp['units_sold']} | Delta: {comp['units_delta']:+d}, {comp['units_delta_pct']:+.1f}%)"),
        ("body", f"Average Ticket:    PHP {period['average_ticket']:,.2f}   (Prev: PHP {comp['average_ticket']:,.2f})"),
        ("blank", ""),
        ("heading", "Payment Method Breakdown"),
    ]
    for pm in period["payment_breakdown"]:
        lines.append(
            ("body", f"  - {pm['label']:<14} {pm['count']:>4} txns   PHP {pm['total']:,.2f}")
        )

    lines.append(("blank", ""))
    lines.append(("heading", "Daily Breakdown"))
    lines.append(("body", "Date          Transactions   Units Sold   Total Sales"))
    lines.append(("body", "--------------------------------------------------------"))
    for day in period["daily_breakdown"]:
        lines.append(
            (
                "body",
                f"{day['date']}    {day['transactions']:>12}   {day['units_sold']:>10}   PHP {day['total_sales']:>10,.2f}",
            )
        )

    # Paginate lines into pages (max ~46 lines per US Letter page)
    pages_lines = []
    current = []
    for item in lines:
        current.append(item)
        if len(current) >= 46:
            pages_lines.append(current)
            current = []
    if current or not pages_lines:
        pages_lines.append(current)

    objects = []

    def add_obj(data):
        objects.append(data)
        return len(objects)

    catalog_id = add_obj(None)  # placeholder 1
    pages_id = add_obj(None)    # placeholder 2
    font_regular_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
    font_bold_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_ids = []
    for page in pages_lines:
        stream_cmds = ["BT"]
        y = 748
        for kind, text in page:
            if kind == "blank":
                y -= 10
                continue
            if kind == "title":
                stream_cmds.append(f"/F2 16 Tf 50 {y} Td ({_pdf_escape(text)}) Tj")
                stream_cmds.append(f"-50 {-y} Td")
                y -= 24
            elif kind == "heading":
                stream_cmds.append(f"/F2 12 Tf 50 {y} Td ({_pdf_escape(text)}) Tj")
                stream_cmds.append(f"-50 {-y} Td")
                y -= 18
            elif kind == "sub":
                stream_cmds.append(f"/F1 10 Tf 50 {y} Td ({_pdf_escape(text)}) Tj")
                stream_cmds.append(f"-50 {-y} Td")
                y -= 15
            else:
                stream_cmds.append(f"/F1 9.5 Tf 50 {y} Td ({_pdf_escape(text)}) Tj")
                stream_cmds.append(f"-50 {-y} Td")
                y -= 14
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("latin-1", errors="replace")
        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R "
            f"/MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_regular_id} 0 R /F2 {font_bold_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode("ascii")
        )
        page_ids.append(page_id)

    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_ids)} >>".encode("ascii")

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for idx, obj_bytes in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{idx} 0 obj\n".encode("ascii"))
        out.write(obj_bytes)
        out.write(b"\nendobj\n")

    xref_pos = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.write(b"0000000000 65535 f \n")
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode("ascii"))
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return out.getvalue()
