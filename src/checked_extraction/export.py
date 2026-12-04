"""Output: one Excel file (and a CSV) for a batch of documents.

Sheet "Documents": one row per document.
Sheet "Lines": one row per line.
Sheet "Taxes and charges": one row per section subtotal, discount, charge and tax,
so a document with several taxes or several sections is shown in full.
Every flagged cell is coloured, and the reasons are written out in plain words.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .checks import Flag, status
from .schema import ExtractedDocument

FLAGGED = PatternFill("solid", fgColor="FFC7CE")   # light red: look at this cell
HEADER = PatternFill("solid", fgColor="DCE6F0")
MONEY = "#,##0.00"

_INDEXED = re.compile(r"(line_items|sections|discounts|charges|taxes)\[(\d+)\]\.(\w+)")


@dataclass
class Result:
    """One processed document: where it came from, what was read, what was flagged."""

    file_name: str
    document: ExtractedDocument
    flags: list[Flag]


def _total_of(items) -> Decimal | None:
    amounts = [i.amount for i in items if i.amount is not None]
    return sum(amounts, Decimal("0")) if amounts else None


def _rate(rate) -> str:
    return f" {rate.normalize():f}%" if rate is not None else ""


def tax_total(doc: ExtractedDocument) -> Decimal | None:
    """All taxes together. A withheld tax counts down."""
    if not any(t.amount is not None for t in doc.taxes):
        return None
    return sum(((-t.amount if t.withheld else t.amount) for t in doc.taxes if t.amount is not None), Decimal("0"))


def tax_details(doc: ExtractedDocument) -> str:
    """Each tax as printed, for example 'GST 5%: 12.00; PST 7%: 16.80'."""
    parts = []
    for t in doc.taxes:
        name = (t.label or "Tax") + _rate(t.rate) + (" (withheld)" if t.withheld else "")
        parts.append(f"{name}: {t.amount:,.2f}" if t.amount is not None else name)
    if doc.tax_included and parts:
        parts.append("included in the prices")
    return "; ".join(parts)


# Column title, how to get the value, which flagged fields colour the cell, is it money
DOC_COLUMNS = [
    ("File", lambda r: r.file_name, (), False),
    ("Status", lambda r: status(r.flags), ("document",), False),
    ("Type", lambda r: "credit note" if r.document.is_credit_note else r.document.doc_type, (), False),
    ("Supplier", lambda r: r.document.supplier_name, ("supplier_name",), False),
    ("Invoice / receipt number", lambda r: r.document.document_number, ("document_number",), False),
    ("Document date", lambda r: r.document.issue_date, ("issue_date",), False),
    ("Due date", lambda r: r.document.due_date, ("due_date",), False),
    ("Currency", lambda r: r.document.currency, ("currency",), False),
    ("Subtotal (lines, before discounts and tax)", lambda r: r.document.subtotal, ("subtotal",), True),
    ("Discounts (all)", lambda r: _total_of(r.document.discounts), ("discounts",), True),
    ("Other charges (delivery, service)", lambda r: _total_of(r.document.charges), ("charges",), True),
    ("Tax total (all taxes)", lambda r: tax_total(r.document), ("taxes",), True),
    ("Tax details (each tax as printed)", lambda r: tax_details(r.document), ("taxes",), False),
    ("Rounding", lambda r: r.document.rounding, ("rounding",), True),
    ("Total (final amount of the document)", lambda r: r.document.total, ("total",), True),
    ("Already paid", lambda r: r.document.amount_paid, ("amount_paid",), True),
    ("Balance due", lambda r: r.document.balance_due, ("balance_due",), True),
    ("Reasons", lambda r: " | ".join(f.reason for f in r.flags), (), False),
]
DOC_WIDTHS = [26, 9, 9, 28, 18, 12, 12, 9, 16, 12, 14, 12, 34, 10, 16, 12, 12, 80]

LINE_TITLES = ["File", "Line", "Section", "Description", "Quantity", "Unit price", "Line discount",
               "Tax rate %", "Amount", "Reasons"]
LINE_FIELDS = [None, None, "section", "description", "quantity", "unit_price", "discount", "tax_rate", "amount", None]
LINE_WIDTHS = [26, 6, 16, 38, 10, 12, 12, 10, 12, 80]

EXTRA_TITLES = ["File", "Kind", "Name as printed", "Rate %", "Amount", "Reasons"]
EXTRA_WIDTHS = [26, 18, 28, 9, 12, 80]


def _plain(value):
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)          # Excel stores numbers this way; shown with 2 decimals
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _flag_groups(flags: list[Flag]):
    """Split flags into document-level field names and per-item reasons."""
    top: set[str] = set()
    items: dict[tuple[str, int], dict[str, list[str]]] = {}
    for f in flags:
        m = _INDEXED.fullmatch(f.field)
        if m:
            group, index, name = m.group(1), int(m.group(2)), m.group(3)
            items.setdefault((group, index), {}).setdefault(name, []).append(f.reason)
            if group != "line_items":
                top.add(group)
        else:
            top.add(f.field)
    return top, items


def document_rows(results: list[Result]) -> list[list]:
    rows = [[title for title, *_ in DOC_COLUMNS]]
    for r in results:
        rows.append([_plain(get(r)) for _, get, _, _ in DOC_COLUMNS])
    return rows


def write_csv(results: list[Result], path: Path | str) -> Path:
    path = Path(path)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:   # utf-8-sig: opens cleanly in Excel
        csv.writer(handle).writerows(document_rows(results))
    return path


def _finish(sheet, widths):
    for col, width in enumerate(widths, start=1):
        cell = sheet.cell(1, col)
        cell.font = Font(bold=True)
        cell.fill = HEADER
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        sheet.column_dimensions[get_column_letter(col)].width = width
    sheet.row_dimensions[1].height = 45
    sheet.freeze_panes = "B2"


def _reasons(by_field: dict[str, list[str]]) -> str:
    return " | ".join(text for texts in by_field.values() for text in texts)


def write_excel(results: list[Result], path: Path | str) -> Path:
    path = Path(path)
    book = Workbook()
    docs = book.active
    docs.title = "Documents"
    lines = book.create_sheet("Lines")
    extras = book.create_sheet("Taxes and charges")

    for row in document_rows(results):
        docs.append(row)
    lines.append(LINE_TITLES)
    extras.append(EXTRA_TITLES)

    line_row = extra_row = 2
    for doc_row, r in enumerate(results, start=2):
        top, items = _flag_groups(r.flags)
        for col, (_, _, fields, is_money) in enumerate(DOC_COLUMNS, start=1):
            cell = docs.cell(doc_row, col)
            if is_money:
                cell.number_format = MONEY
            if any(f in top for f in fields):
                cell.fill = FLAGGED
        if r.flags:
            docs.cell(doc_row, 2).fill = FLAGGED                                  # Status
        docs.cell(doc_row, len(DOC_COLUMNS)).alignment = Alignment(wrap_text=True, vertical="top")

        for i, line in enumerate(r.document.line_items, start=1):
            flagged = items.get(("line_items", i), {})
            values = [r.file_name, i] + [_plain(getattr(line, f)) for f in LINE_FIELDS[2:-1]] + [_reasons(flagged)]
            lines.append(values)
            for col, field in enumerate(LINE_FIELDS, start=1):
                cell = lines.cell(line_row, col)
                if field in ("unit_price", "discount", "amount"):
                    cell.number_format = MONEY
                if field in flagged:
                    cell.fill = FLAGGED
            line_row += 1

        doc = r.document
        entries = [("sections", i, "Section subtotal", s.name, None, s.subtotal, "subtotal")
                   for i, s in enumerate(doc.sections, start=1)]
        entries += [("discounts", i, "Discount", d.label, None, d.amount, "amount")
                    for i, d in enumerate(doc.discounts, start=1)]
        entries += [("charges", i, "Charge", c.label, None, c.amount, "amount")
                    for i, c in enumerate(doc.charges, start=1)]
        entries += [("taxes", i, "Tax withheld" if t.withheld else "Tax", t.label, t.rate, t.amount, "amount")
                    for i, t in enumerate(doc.taxes, start=1)]
        for group, i, kind, name, rate, amount, field in entries:
            flagged = items.get((group, i), {})
            extras.append([r.file_name, kind, name, _plain(rate), _plain(amount), _reasons(flagged)])
            extras.cell(extra_row, 5).number_format = MONEY
            if field in flagged:
                extras.cell(extra_row, 5).fill = FLAGGED
            extra_row += 1

    _finish(docs, DOC_WIDTHS)
    _finish(lines, LINE_WIDTHS)
    _finish(extras, EXTRA_WIDTHS)
    book.save(path)
    return path
