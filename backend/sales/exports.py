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
                raw_text = str(val if val is not None else "")
                if raw_text and raw_text[0] in ("=", "+", "-", "@", "\t", "\r"):
                    raw_text = f"'{raw_text}"
                text = escape(raw_text)
                lines.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'
                )
        lines.append("</row>")
    lines.append("</sheetData>")
    lines.append("</worksheet>")
    return "".join(lines).encode("utf-8")


def build_sales_report_xlsx(report):
    """Generate a simple .xlsx workbook showing Daily, Weekly, and Monthly sales."""
    overview = report.get("overview") or {}
    daily = overview.get("daily") or report["period"]
    weekly = overview.get("weekly") or report["period"]
    monthly = overview.get("monthly") or report["period"]

    rows = [
        ["Hotdog ni Besh POS - Sales Report"],
        ["Generated Date", daily["end_date"]],
        [],
        ["Period", "Date Range", "Orders", "Units Sold", "Total Sales (PHP)"],
        ["Daily Sales (Today)", daily["start_date"], daily["transactions_count"], daily["units_sold"], daily["total_sales"]],
        ["Weekly Sales (7 Days)", f"{weekly['start_date']} to {weekly['end_date']}", weekly["transactions_count"], weekly["units_sold"], weekly["total_sales"]],
        ["Monthly Sales (30 Days)", f"{monthly['start_date']} to {monthly['end_date']}", monthly["transactions_count"], monthly["units_sold"], monthly["total_sales"]],
    ]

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
    """PDF showing Daily, Weekly and Monthly sales."""
    overview = report.get("overview") or {}
    daily = overview.get("daily") or report["period"]
    weekly = overview.get("weekly") or report["period"]
    monthly = overview.get("monthly") or report["period"]

    lines = [
        ("title", "Hotdog ni Besh POS - Sales Report"),
        ("sub", f"Generated: {daily['end_date']}"),
        ("blank", ""),
        ("heading", "Daily, Weekly & Monthly Sales Summary"),
        ("body", "Period                    Orders    Units    Total Sales"),
        ("body", "--------------------------------------------------------"),
        (
            "body",
            f"Daily (Today)             {daily['transactions_count']:>6}   {daily['units_sold']:>6}   PHP {daily['total_sales']:>10,.2f}",
        ),
        (
            "body",
            f"Weekly (Last 7 Days)      {weekly['transactions_count']:>6}   {weekly['units_sold']:>6}   PHP {weekly['total_sales']:>10,.2f}",
        ),
        (
            "body",
            f"Monthly (Last 30 Days)    {monthly['transactions_count']:>6}   {monthly['units_sold']:>6}   PHP {monthly['total_sales']:>10,.2f}",
        ),
    ]
    return _render_pdf(lines)


RIGHT_EDGE = 50 + 52 * 5.7  # right edge of the transaction table


def _render_pdf(lines):
    """Render (style, text) lines into a PDF byte string, paginated."""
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
            elif kind == "right":
                # Right-aligned to the table's right edge (Courier 9.5pt is 5.7pt per char)
                x = max(50, int(RIGHT_EDGE - len(text) * 5.95))
                stream_cmds.append(f"/F2 12 Tf {x} {y} Td ({_pdf_escape(text)}) Tj")
                stream_cmds.append(f"{-x} {-y} Td")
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


def build_transactions_pdf(transactions, date_label, count, total, downloaded_by="", summaries=None):
    """PDF of the transaction history: date at the top, one aligned row per order, total at the bottom."""
    from django.utils import timezone as _tz

    if date_label in ("", "all dates") and transactions:
        days = sorted({_tz.localtime(t.created_at).date() for t in transactions})
        date_label = (
            days[0].isoformat()
            if days[0] == days[-1]
            else f"{days[0].isoformat()} to {days[-1].isoformat()}"
        )

    header = f"{'Reference':<20} {'Cashier':<11} {'Items':>5}  {'Total (PHP)':>12}"
    summary_lines = []
    if summaries:
        summary_lines = [
            ("heading", "Sales Summary"),
            ("body", f"{'Period':<26} {'Orders':>6} {'Units':>7}  {'Total (PHP)':>12}"),
            ("body", "-" * len(header)),
        ]
        for label, sm in summaries:
            summary_lines.append((
                "body",
                f"{label:<26} {sm['transactions_count']:>6} {sm['units_sold']:>7}  {sm['total_sales']:>12,.2f}",
            ))
        summary_lines.append(("blank", ""))
    lines = [
        ("title", "Hotdog ni Besh POS - Transaction History"),
        ("sub", f"Date: {date_label}"),
        ("sub", f"Orders: {count}"),
        ("sub", f"Downloaded by: {downloaded_by}"),
        ("blank", ""),
        *summary_lines,
        ("heading", "Orders"),
        ("body", header),
        ("body", "-" * len(header)),
    ]
    for t in transactions:
        cashier = (t.cashier_name or "POS")[:10]
        items = getattr(t, "items_count", 0)
        lines.append((
            "body",
            f"{t.reference:<20} {cashier:<11} {items:>5}  {t.total_amount:>12,.2f}",
        ))
    lines += [
        ("blank", ""),
        ("body", "-" * len(header)),
        ("right", f"Total: PHP {total:,.2f}"),
    ]
    return _render_pdf(lines)
