"""Output: one Excel file (and a CSV) for a batch of documents.

Sheet "Documents": a first line that counts the results, then one row per document.
Sheet "Better picture needed": one row per scan or photo that was turned away,
with its blur and one sentence. Such a picture gives no values, so it has no row
on the other sheets.
Sheet "Lines": one row per line.
Sheet "Taxes and charges": one row per section subtotal, discount, charge and tax,
so a document with several taxes or several sections is shown in full.
Sheet "Rounded values": every amount that is shown differently from how it was
printed, with both forms side by side (see rounding.py for the rule).
Sheet "How to read this file": what each status, colour and empty cell means.
On the Documents sheet a cell with no value says in grey words why it has none.
The CSV file keeps such cells empty, so other programs can read it.
Every flagged cell is coloured, and the reasons are written out in plain words.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .checks import Flag, status
from .picture import POOR_LINE, SOFT_LINE
from .rounding import as_printed, shown
from .schema import ExtractedDocument

FLAGGED = PatternFill("solid", fgColor="FFC7CE")   # light red: look at this cell
HEADER = PatternFill("solid", fgColor="DCE6F0")
NONE_FOUND = "none found"                           # the words written into a cell that has no value, by reason
NOT_NEEDED = "not needed: PDF with text"
NOT_COMPARED = "not compared"
NOT_MEASURED = "not measured"
AWAY_SHEET = "Better picture needed"
QUIET = Font(italic=True, color="808080")           # these words are not values: grey and slanted
HOW_TO_READ = [
    ("Status OK", "Every check passed. For a scan or photo: the picture is clear and the readers gave the same values."),
    ("Status Check", "Look at the red cells. The Reasons column, at the far right, says why."),
    ("Sheet Better picture needed", "Scans and photos that were turned away: the picture is too soft, or two readers "
                                    "could not agree on it, or the usual reader gave different answers when it read "
                                    "the picture twice. No values are given for such a picture, because it was not "
                                    "really read. Ask for a sharper scan or photo."),
    (NONE_FOUND, "No such value was found on the document. Usually the document does not print it "
                 "(for example no due date, no discount, nothing already paid)."),
    (NOT_NEEDED, "In the columns Reading agreement and Picture blur: this file is a PDF with its text stored inside. "
                 "It is read once, and every number, the supplier, the document number and the dates are checked "
                 "against that text, so a second reader and a sharpness measure are not needed."),
    (NOT_COMPARED, "In the column Reading agreement: a scan or photo that only one reader read."),
    (NOT_MEASURED, "In the column Picture blur: the sharpness of this picture could not be measured."),
    ("Reading agreement %", "For scans and photos: the share of filled-in fields on which two readers gave the same value."),
    ("Picture blur %", "For scans and photos, measured by the program, not by an AI model: how wide the blurred edge "
                       f"of a letter is, as a percent of the letter's height. Up to {round(SOFT_LINE * 100)}: clear. "
                       f"Above {round(SOFT_LINE * 100)}: soft, so similar digits (6 and 8, 3 and 5) can be mistaken; "
                       "the invoice / receipt number is marked red on that document: compare it with the picture. "
                       f"Above {round(POOR_LINE * 100)}: the picture is turned away."),
    ("Payment terms", "As printed, for example Net 30. When the terms give a number of days, the document date plus "
                      "those days must give the due date; if not, the due date is marked. This checks the days "
                      "between the two dates, not the dates themselves."),
    ("Empty cells on the other sheets", "The same as \"none found\": that line or tax has no such value."),
    ("The CSV file", "Keeps all these cells empty, so that other programs can read it."),
    ("What cannot be promised", "A value that two readers misread in the same way can still pass when the picture "
                                "measures as clear. On a soft picture only the invoice / receipt number is marked: "
                                "in the tests the dates on soft pictures were read right, but no check confirms them."),
]


def words_for_empty(result: "Result", title: str) -> Optional[str]:
    """What to write in a cell of the Documents sheet that has no value; None to leave it empty."""
    if title in ("File", "Status", "Reasons"):
        return None
    if title.startswith("Reading agreement"):
        if result.has_text:
            return NOT_NEEDED
        return NOT_COMPARED if result.has_text is False and not result.turned_away else None
    if title.startswith("Picture blur"):
        if result.has_text:
            return NOT_NEEDED
        return NOT_MEASURED if result.has_text is False else None
    return None if result.turned_away else NONE_FOUND
MONEY = {2: "#,##0.00", 0: "#,##0"}
AS_PRINTED = "#,##0.00######"                      # unit prices keep every decimal they were printed with

_INDEXED = re.compile(r"(line_items|sections|discounts|charges|taxes)\[(\d+)\]\.(\w+)")


@dataclass
class Result:
    """One processed document: where it came from, what was read, what was flagged."""

    file_name: str
    document: ExtractedDocument
    flags: list[Flag]
    agreement: Optional[int] = None      # for pictures read by two readers: percent of fields they agree on
    turned_away: bool = False            # the picture is too poor: its values are not given as results
    has_text: Optional[bool] = None      # True: a PDF with text inside; False: a scan or photo; None: not known
    blur: Optional[int] = None           # for pictures: the blurred edge of a letter as a percent of its height


def result_status(result: "Result") -> str:
    return "Better picture needed" if result.turned_away else status(result.flags)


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


def tax_details(doc: ExtractedDocument, decimals: int = 2) -> str:
    """Each tax as shown, for example 'GST 5%: 12.00; PST 7%: 16.80'."""
    parts = []
    for t in doc.taxes:
        name = (t.label or "Tax") + _rate(t.rate) + (" (withheld)" if t.withheld else "")
        if t.amount is None:
            parts.append(name)
        else:
            amount = shown(t.amount, decimals)
            parts.append(f"{name}: {amount:,.0f}" if decimals == 0 else f"{name}: {as_printed(amount)}")
    if doc.tax_included and parts:
        parts.append("included in the prices")
    return "; ".join(parts)


# Column title, how to get the value, which flagged fields colour the cell, is it an amount of money
DOC_COLUMNS = [
    ("File", lambda r: r.file_name, (), False),
    ("Status", result_status, ("document",), False),
    ("Reading agreement % (two readers; scans and photos only)", lambda r: r.agreement, (), False),
    ("Picture blur % (scans and photos only; lower is clearer)", lambda r: r.blur, (), False),
    ("Type", lambda r: "credit note" if r.document.is_credit_note else r.document.doc_type,
     ("doc_type", "is_credit_note"), False),
    ("Supplier", lambda r: r.document.supplier_name, ("supplier_name",), False),
    ("Invoice / receipt number", lambda r: r.document.document_number, ("document_number",), False),
    ("Document date", lambda r: r.document.issue_date, ("issue_date",), False),
    ("Due date", lambda r: r.document.due_date, ("due_date",), False),
    ("Payment terms (as printed)", lambda r: r.document.payment_terms, ("payment_terms",), False),
    ("Currency", lambda r: r.document.currency, ("currency",), False),
    ("Subtotal (lines, before discounts and tax)", lambda r: r.document.subtotal, ("subtotal",), True),
    ("Discounts (all)", lambda r: _total_of(r.document.discounts), ("discounts",), True),
    ("Other charges (delivery, service)", lambda r: _total_of(r.document.charges), ("charges",), True),
    ("Tax total (all taxes)", lambda r: tax_total(r.document), ("taxes",), True),
    ("Tax details (each tax as printed)", None, ("taxes", "tax_included"), False),
    ("Rounding", lambda r: r.document.rounding, ("rounding",), True),
    ("Total (final amount of the document)", lambda r: r.document.total, ("total",), True),
    ("Already paid", lambda r: r.document.amount_paid, ("amount_paid",), True),
    ("Balance due", lambda r: r.document.balance_due, ("balance_due",), True),
    ("Reasons", lambda r: " | ".join(f.reason for f in r.flags), (), False),
]
DOC_WIDTHS = [26, 21, 14, 14, 11, 28, 18, 12, 12, 16, 9, 16, 12, 14, 12, 34, 10, 16, 12, 12, 80]

LINE_TITLES = ["File", "Line", "Section", "Description", "Quantity", "Unit price", "Line discount",
               "Tax rate %", "Amount", "Reasons"]
LINE_FIELDS = [None, None, "section", "description", "quantity", "unit_price", "discount", "tax_rate", "amount", None]
LINE_ROUNDED = {"discount": "Line discount", "amount": "Amount"}       # unit price and quantity stay as printed
LINE_WIDTHS = [26, 6, 16, 38, 10, 12, 12, 10, 12, 80]

EXTRA_TITLES = ["File", "Kind", "Name as printed", "Rate %", "Amount", "Reasons"]
EXTRA_WIDTHS = [26, 18, 28, 9, 12, 80]

ROUNDED_TITLES = ["File", "Sheet", "Which value", "As printed (the checks use this)", "Shown as"]
ROUNDED_WIDTHS = [26, 18, 44, 22, 14]

AWAY_TITLES = ["File", "Picture blur %", "What to do"]
AWAY_WIDTHS = [40, 14, 100]


@dataclass
class _Sheets:
    """Everything that goes into the output, built once and then written as Excel or CSV."""

    documents: list[list] = field(default_factory=list)       # documents that give values, in the order read
    results: list["Result"] = field(default_factory=list)      # the Result behind each row of documents
    away: list[list] = field(default_factory=list)             # turned-away pictures: file, blur, one sentence
    away_full: list[list] = field(default_factory=list)        # the same pictures as rows shaped like documents (CSV)
    lines: list[list] = field(default_factory=list)
    extras: list[list] = field(default_factory=list)
    rounded: list[list] = field(default_factory=list)          # file, sheet, which value, as printed, shown as
    flagged: dict[str, set[tuple[int, int]]] = field(default_factory=lambda: {"documents": set(), "lines": set(), "extras": set()})


def _plain(value):
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)          # Excel stores numbers this way; the cell format decides how it looks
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


def _reasons(by_field: dict[str, list[str]]) -> str:
    return " | ".join(text for texts in by_field.values() for text in texts)


def build(results: list[Result], decimals: int = 2) -> _Sheets:
    """Work out every row of every sheet. Amounts are shown by the rule in rounding.py."""
    out = _Sheets()

    def amount(value, file_name, sheet, which):
        """The shown form of a printed amount; the difference, if any, is written down."""
        if value is None:
            return None
        display = shown(value, decimals)
        if display != value:
            out.rounded.append([file_name, sheet, which, as_printed(value),
                                f"{display:,.0f}" if decimals == 0 else as_printed(display)])
        return display

    for r in results:
        doc, name = r.document, r.file_name
        top, items = _flag_groups(r.flags)
        row, row_number = [], len(out.documents)
        if r.turned_away:                      # too poor to rely on: say so on its own sheet, and give no values
            reason = " | ".join(f.reason for f in r.flags)
            keep = {"File": name, "Status": result_status(r), "Reasons": reason}
            out.away.append([name, r.blur, reason])
            out.away_full.append([r.agreement if title.startswith("Reading agreement")
                                  else r.blur if title.startswith("Picture blur") else keep.get(title)
                                  for title, *_rest in DOC_COLUMNS])
            continue
        for col, (title, get, fields, is_money) in enumerate(DOC_COLUMNS):
            if title.startswith("Tax details"):
                value = tax_details(doc, decimals)
            else:
                value = get(r)
                if is_money:
                    value = amount(value, name, "Documents", title)
            row.append(_plain(value))
            if any(f in top for f in fields) or (title == "Status" and r.flags):
                out.flagged["documents"].add((row_number, col))
        out.documents.append(row)
        out.results.append(r)

        for i, line in enumerate(doc.line_items, start=1):
            flagged = items.get(("line_items", i), {})
            values = [name, i]
            for f in LINE_FIELDS[2:-1]:
                value = getattr(line, f)
                if f in LINE_ROUNDED:
                    value = amount(value, name, "Lines", f"Line {i}: {LINE_ROUNDED[f]}")
                values.append(_plain(value))
            values.append(_reasons(flagged))
            for col, f in enumerate(LINE_FIELDS):
                if f in flagged:
                    out.flagged["lines"].add((len(out.lines), col))
            out.lines.append(values)

        entries = [("sections", i, "Section subtotal", s.name, None, s.subtotal, "subtotal")
                   for i, s in enumerate(doc.sections, start=1)]
        entries += [("discounts", i, "Discount", d.label, None, d.amount, "amount")
                    for i, d in enumerate(doc.discounts, start=1)]
        entries += [("charges", i, "Charge", c.label, None, c.amount, "amount")
                    for i, c in enumerate(doc.charges, start=1)]
        entries += [("taxes", i, "Tax withheld" if t.withheld else "Tax", t.label, t.rate, t.amount, "amount")
                    for i, t in enumerate(doc.taxes, start=1)]
        for group, i, kind, label, rate, value, flag_field in entries:
            flagged = items.get((group, i), {})
            display = amount(value, name, "Taxes and charges", f"{kind}: {label or ''}".strip())
            if flag_field in flagged:
                out.flagged["extras"].add((len(out.extras), 4))
            out.extras.append([name, kind, label, _plain(rate), _plain(display), _reasons(flagged)])
    return out


def document_rows(results: list[Result], decimals: int = 2) -> list[list]:
    """Titles, then one row per document that gives values, then the turned-away pictures (no values)."""
    sheets = build(results, decimals)
    return [[title for title, *_ in DOC_COLUMNS]] + sheets.documents + sheets.away_full


def count_line(results: list[Result]) -> str:
    """The first line of the Documents sheet: how many documents, how many OK, how many to look at."""
    kept = [r for r in results if not r.turned_away]
    away = len(results) - len(kept)
    ok = sum(1 for r in kept if not r.flags)
    text = f"{len(kept)} document{'' if len(kept) == 1 else 's'}: {ok} OK, {len(kept) - ok} to check."
    if away:
        text += (f" {away} more picture{' needs' if away == 1 else 's need'} a sharper scan or photo: "
                 f"see the sheet \"{AWAY_SHEET}\".")
    return text


def write_csv(results: list[Result], path: Path | str, decimals: int = 2) -> Path:
    """One row per file, turned-away pictures last and without values. If any amount was rounded, a second
    file next to it lists those amounts as printed."""
    path = Path(path)
    sheets = build(results, decimals)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:   # utf-8-sig: opens cleanly in Excel
        csv.writer(handle).writerows([[title for title, *_ in DOC_COLUMNS]] + sheets.documents + sheets.away_full)
    if sheets.rounded:
        with path.with_name(path.stem + "_rounded_values.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            csv.writer(handle).writerows([ROUNDED_TITLES] + sheets.rounded)
    return path


def _finish(sheet, widths, titles_row: int = 1):
    for col, width in enumerate(widths, start=1):
        cell = sheet.cell(titles_row, col)
        cell.font = Font(bold=True)
        cell.fill = HEADER
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        sheet.column_dimensions[get_column_letter(col)].width = width
    sheet.row_dimensions[titles_row].height = 45
    sheet.freeze_panes = f"B{titles_row + 1}"


DOC_FIRST_ROW = 3          # Documents sheet: row 1 counts the results, row 2 holds the titles, values start here


def write_excel(results: list[Result], path: Path | str, decimals: int = 2) -> Path:
    """decimals=2: amounts as printed, rounded only when they have more than two decimals.
    decimals=0: whole numbers, for a customer who asks for them."""
    path = Path(path)
    sheets = build(results, decimals)
    money = MONEY[decimals]
    book = Workbook()
    docs = book.active
    docs.title = "Documents"
    away = book.create_sheet(AWAY_SHEET)
    lines = book.create_sheet("Lines")
    extras = book.create_sheet("Taxes and charges")
    rounded = book.create_sheet("Rounded values")
    how = book.create_sheet("How to read this file")

    docs.append([count_line(results)])
    docs.cell(1, 1).font = Font(bold=True)
    docs.append([title for title, *_ in DOC_COLUMNS])
    for n, row in enumerate(sheets.documents):
        docs.append(row)
        for col, (title, _, _, is_money) in enumerate(DOC_COLUMNS):
            cell = docs.cell(n + DOC_FIRST_ROW, col + 1)
            if cell.value in (None, ""):
                words = words_for_empty(sheets.results[n], title)
                if words:
                    cell.value, cell.font = words, QUIET
            if is_money:
                cell.number_format = money
            if (n, col) in sheets.flagged["documents"]:
                cell.fill = FLAGGED
        docs.cell(n + DOC_FIRST_ROW, len(DOC_COLUMNS)).alignment = Alignment(wrap_text=True, vertical="top")

    away.append(AWAY_TITLES)
    for row in sheets.away or [["No picture was turned away."]]:
        away.append(row)
        away.cell(away.max_row, 3).alignment = Alignment(wrap_text=True, vertical="top")

    lines.append(LINE_TITLES)
    for n, row in enumerate(sheets.lines):
        lines.append(row)
        for col, f in enumerate(LINE_FIELDS):
            cell = lines.cell(n + 2, col + 1)
            if f in LINE_ROUNDED:
                cell.number_format = money
            elif f == "unit_price":
                cell.number_format = AS_PRINTED
            if (n, col) in sheets.flagged["lines"]:
                cell.fill = FLAGGED

    extras.append(EXTRA_TITLES)
    for n, row in enumerate(sheets.extras):
        extras.append(row)
        extras.cell(n + 2, 5).number_format = money
        if (n, 4) in sheets.flagged["extras"]:
            extras.cell(n + 2, 5).fill = FLAGGED

    rounded.append(ROUNDED_TITLES)
    for row in sheets.rounded or [["No amount was rounded: every amount is shown exactly as printed."]]:
        rounded.append(row)

    _finish(docs, DOC_WIDTHS, titles_row=2)
    _finish(away, AWAY_WIDTHS)
    _finish(lines, LINE_WIDTHS)
    _finish(extras, EXTRA_WIDTHS)
    _finish(rounded, ROUNDED_WIDTHS)
    how.append(["What you see", "What it means"])
    for row in HOW_TO_READ:
        how.append(list(row))
        how.cell(how.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")
    _finish(how, [30, 110])
    book.save(path)
    return path
