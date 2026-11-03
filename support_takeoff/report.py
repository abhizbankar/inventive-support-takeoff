"""Writes the client report (TAG NUMBER, TYPE, A–Z) as .xlsx and .ods, plus a QC sheet,
reads an existing report so a batch can be merged into it, and writes a commented copy of the client list."""
import re
import string
from copy import copy
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl
import openpyxl.utils
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from odf.opendocument import OpenDocumentSpreadsheet
from odf.style import Style, TableCellProperties, TableColumnProperties, TextProperties
from odf.table import Table, TableCell, TableColumn, TableRow
from odf.text import P

from . import check
from .check import TagResult
from .client_list import ClientList

LETTERS = list(string.ascii_uppercase)
REPORT_HEADER = ["TAG NUMBER", "TYPE", *LETTERS]
QC_HEADER = ["Sl.No", "Deck", "Sheet", "Tag Number", "Client Type", "DWG Type", "Status", "Confidence",
             "Reported (mm)", "Exact (mm)", "Checks", "DWG's own dimensions", "Notes"]
HEADER_FILL = "F2AA84"   # same peach header as the existing UPDATED report
FONT = "Aptos Narrow"


def in_report(result: TagResult) -> bool:
    """Rows that go to the client sheet: drawings that match a type on the sheet exactly. A type mismatch
    is reported under the drawing's own type (as done by hand). Anything else is manual work, listed in QC."""
    return result.status == check.OK or (result.status == check.MISMATCH and result.confidence != "check")


# Tags the tool held back and an engineer then fixed or confirmed in the review are in the report too; this column
# (after Z, so the client's layout is untouched and it is easy to delete) says so, for a second look.
REVIEW_HEADER = "FIXED IN REVIEW"
REVIEW_FILL = "FFE699"
AUTO_FILL = "F8CBAD"     # confirmed with Confirm all, unseen: the tag and its note stand out
AUTO_NOTE = "Recheck: confirmed with Confirm all, not looked at one by one"


def review_note(result: TagResult) -> str:
    """How a held-back tag got into the report ("" for one the tool measured on its own from the sheet)."""
    notes = " | ".join(result.notes)
    if check.AUTO_CONFIRMED in result.notes:
        return AUTO_NOTE
    if result.confidence != "confirmed":
        # measured on its own, but by a rule an engineer taught in an earlier review
        return "Recheck: measured by a rule taught in the review" if "measured as taught" in notes else ""
    if "views lined up in the review" in notes:
        how = "views lined up by hand"
    elif "edges clicked in the review" in notes:
        how = "lengths picked by hand"
    else:
        how = "values confirmed by hand"
    return f"Recheck: {how}"


@dataclass
class ReportRow:
    tag: str
    type: object
    dims: dict[str, object] = field(default_factory=dict)
    review: str = ""

    def cells(self, with_review: bool = False) -> list:
        return [self.tag, self.type, *(self.dims.get(letter) for letter in LETTERS)] + ([self.review] if with_review else [])


def _header(report: list[ReportRow]) -> tuple[list[str], bool]:
    with_review = any(row.review for row in report)
    return REPORT_HEADER + ([REVIEW_HEADER] if with_review else []), with_review


def safe_filename(name: str, default: str = "SUPPORT_UPDATED") -> str:
    """A user-entered report name made safe for Windows; extension stripped."""
    name = re.sub(r"\.(xlsx|ods|xls)$", "", (name or "").strip(), flags=re.I)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name[:150] or default


def _number(value):
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


# ---------- reading an existing report ----------

ODS_NS = {"table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
          "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
          "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0"}


def _ods_rows(path: Path) -> list[list]:
    root = ET.fromstring(zipfile.ZipFile(path).read("content.xml"))
    table = root.find(".//table:table", ODS_NS)
    rows = []
    for tr in table.iter(f"{{{ODS_NS['table']}}}table-row"):
        row = []
        for tc in tr:
            if not tc.tag.endswith(("table-cell", "covered-table-cell")):
                continue
            repeat = min(int(tc.get(f"{{{ODS_NS['table']}}}number-columns-repeated", "1")), 64)
            value = tc.get(f"{{{ODS_NS['office']}}}value")
            if value is None:
                value = "\n".join("".join(p.itertext()) for p in tc.findall("text:p", ODS_NS)) or None
            row += [value] * repeat
        rows.append(row)
    return rows


def read_report(path: Path) -> list[ReportRow]:
    if path.suffix.lower() == ".ods":
        raw = _ods_rows(path)
    else:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        raw = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
        wb.close()
    header_at = next((i for i, r in enumerate(raw) if r and str(r[0] or "").strip().upper() == "TAG NUMBER"), None)
    if header_at is None:
        raise ValueError("The existing report has no 'TAG NUMBER' header")
    header = [str(h or "").strip().upper() for h in raw[header_at]]
    rows = []
    for r in raw[header_at + 1:]:
        if not r or not r[0] or not str(r[0]).strip():
            continue
        values = dict(zip(header, r))
        dims = {k: _number(values[k]) for k in LETTERS if values.get(k) not in (None, "")}
        rows.append(ReportRow(str(r[0]).strip(), _number(values.get("TYPE")), dims, str(values.get(REVIEW_HEADER) or "")))
    return rows


def merge_rows(existing: list[ReportRow], results: list[TagResult]) -> list[ReportRow]:
    """Existing rows keep their place; rows for tags in this batch are replaced; new tags are appended."""
    fresh = {r.tag: ReportRow(r.tag, r.dwg_type, dict(r.dims), review_note(r)) for r in results if in_report(r)}
    merged = [fresh.pop(row.tag, row) for row in existing]
    merged += [row for row in fresh.values()]
    return merged


def _checks_text(result: TagResult) -> str:
    lines = []
    for letter in result.exact:
        checks = result.checks.get(letter, [])
        if not checks:
            lines.append(f"{letter}: measured once")
        else:
            lines.append(f"{letter}: " + "; ".join(f"{'agrees with' if ok else 'DISAGREES with'} {what}"
                                                  for what, ok in checks))
    return "\n".join(lines)


def qc_rows(results: list[TagResult]) -> list[list]:
    def fmt(d):
        return " ".join(f"{k}={v:g}" if isinstance(v, float) else f"{k}={v}" for k, v in d.items())
    return [[r.sl_no, r.deck, r.sheet.capitalize(), r.tag, r.client_type, r.dwg_type, r.status, r.confidence,
             fmt(r.dims), fmt(r.exact), _checks_text(r), fmt(r.dwg_labels), " | ".join(r.notes)] for r in results]


# ---------- writing ----------

def write_xlsx(path: Path, report: list[ReportRow], qc: list[list]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    header_font = Font(name=FONT, bold=False)
    body_font = Font(name=FONT)
    fill = PatternFill("solid", fgColor=HEADER_FILL)
    header, with_review = _header(report)
    ws.append(header)
    for cell in ws[1]:
        cell.fill, cell.font = fill, header_font
    for row in report:
        ws.append(row.cells(with_review))
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.font = body_font
    ws.column_dimensions["A"].width = 20
    if with_review:
        col = len(header)
        ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = 34
        review_fill = PatternFill("solid", fgColor=REVIEW_FILL)
        auto_fill = PatternFill("solid", fgColor=AUTO_FILL)
        for (cell,) in ws.iter_rows(min_row=2, min_col=col, max_col=col):
            if cell.value == AUTO_NOTE:
                cell.fill = ws.cell(cell.row, 1).fill = auto_fill
            elif cell.value:
                cell.fill = review_fill
    ws.freeze_panes = "A2"

    qs = wb.create_sheet("QC")
    qs.append(QC_HEADER)
    for cell in qs[1]:
        cell.fill, cell.font = fill, Font(name=FONT, bold=True)
    for row in qc:
        qs.append(row)
    for col, width in zip("ABCDEFGHIJKLM", (7, 7, 9, 20, 11, 10, 22, 14, 18, 22, 60, 24, 70)):
        qs.column_dimensions[col].width = width
    for row in qs.iter_rows(min_row=2):
        for cell in row:
            cell.font = body_font
            cell.alignment = Alignment(vertical="top", wrap_text=cell.column in (11, 13))
    qs.freeze_panes = "A2"
    qs.auto_filter.ref = qs.dimensions
    wb.save(path)


def _ods_cell(value, style=None) -> TableCell:
    kwargs = {"stylename": style} if style else {}
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        cell = TableCell(valuetype="float", value=value, **kwargs)
    else:
        cell = TableCell(valuetype="string", **kwargs)
    if value not in (None, ""):
        cell.addElement(P(text=str(value)))
    return cell


def write_ods(path: Path, report: list[ReportRow], qc: list[list]) -> None:
    doc = OpenDocumentSpreadsheet()
    head = Style(name="head", family="table-cell")
    head.addElement(TableCellProperties(backgroundcolor=f"#{HEADER_FILL}"))
    head.addElement(TextProperties(fontname=FONT, fontfamily=FONT))
    body = Style(name="body", family="table-cell")
    body.addElement(TextProperties(fontname=FONT, fontfamily=FONT))
    wide = Style(name="wide", family="table-column")
    wide.addElement(TableColumnProperties(columnwidth="4.2cm"))
    for s in (head, body, wide):
        doc.automaticstyles.addElement(s)

    def sheet(name, header, rows, first_col_wide=True):
        table = Table(name=name)
        if first_col_wide:
            table.addElement(TableColumn(stylename=wide))
        tr = TableRow()
        for h in header:
            tr.addElement(_ods_cell(h, head))
        table.addElement(tr)
        for values in rows:
            tr = TableRow()
            for v in values:
                tr.addElement(_ods_cell(v, body))
            table.addElement(tr)
        doc.spreadsheet.addElement(table)

    header, with_review = _header(report)
    sheet("Sheet1", header, [r.cells(with_review) for r in report])
    sheet("QC", QC_HEADER, qc, first_col_wide=False)
    doc.save(str(path))


MISSING_FILL = "FFE699"   # rows still to fill in


def write_sheet_template(client: ClientList, path: Path) -> None:
    """Copy of the client list ready for a mixed run: a Sheet column (Internal / External drop-down), and the
    rows that still need a value highlighted. Nothing else in the list is changed."""
    wb = openpyxl.load_workbook(client.path)
    ws = wb[client.sheet]
    col = client.columns.get("sheet")
    if col is None:
        col = ws.max_column + 1
        header = ws.cell(row=client.header_row, column=col, value="Sheet")
        tag_header = ws.cell(row=client.header_row, column=client.columns["tag"])
        header.font, header.fill = copy(tag_header.font), copy(tag_header.fill)
        header.border, header.alignment = copy(tag_header.border), copy(tag_header.alignment)
        ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = 12
    letter = openpyxl.utils.get_column_letter(col)
    last = max((t.row for t in client.tags), default=client.header_row)
    choices = DataValidation(type="list", formula1='"Internal,External"', allow_blank=True,
                             error="Choose Internal or External", errorTitle="Sheet", showErrorMessage=True)
    ws.add_data_validation(choices)
    choices.add(f"{letter}{client.header_row + 1}:{letter}{last}")
    fill = PatternFill("solid", fgColor=MISSING_FILL)
    for tag in client.without_sheet():
        ws.cell(row=tag.row, column=col).fill = fill
    wb.save(path)


def write_client_copy(client: ClientList, results: list[TagResult], path: Path) -> None:
    """Copy of the client list with Comments filled in for anything the engineer must look at."""
    by_tag = {r.tag: r for r in results}
    wb = openpyxl.load_workbook(client.path)
    ws = wb[client.sheet]
    col = client.columns.get("comments")
    if col is None:
        col = ws.max_column + 1
        ws.cell(row=min(t.row for t in client.tags) - 1 if client.tags else 1, column=col, value="Comments")
    for tag in client.tags:
        r = by_tag.get(tag.tag)
        if not r or r.status in (check.OK, check.UNIQUE_SKIPPED):
            continue
        comment = r.status if not r.notes else f"{r.status}: {r.notes[0]}"
        ws.cell(row=tag.row, column=col, value=comment)
    wb.save(path)
