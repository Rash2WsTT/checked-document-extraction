import csv
from datetime import date
from decimal import Decimal as D

from openpyxl import load_workbook

from checked_extraction.checks import review
from checked_extraction.export import Result, write_csv, write_excel
from checked_extraction.schema import Adjustment, ExtractedDocument, LineItem, Section, Tax

TODAY = date(2026, 12, 3)
RED = "FFC7CE"


def make(total=D("441.72"), second_amount=D("136.00"), pst=D("26.67"), labour=D("136.00")):
    return ExtractedDocument(
        doc_type="invoice", supplier_name="Oakline Electrical", document_number="INV-2002",
        issue_date=date(2026, 9, 9), due_date=date(2026, 10, 9), currency="CAD",
        line_items=[
            LineItem(section="Materials", description="Extension lead", quantity=D("10"), unit_price=D("24.50"),
                     amount=D("245.00")),
            LineItem(section="Labour", description="Fitting", quantity=D("2"), unit_price=D("68.00"),
                     amount=second_amount),
        ],
        sections=[Section(name="Materials", subtotal=D("245.00")), Section(name="Labour", subtotal=labour)],
        subtotal=D("381.00"), charges=[Adjustment(label="Delivery", amount=D("15.00"))],
        taxes=[Tax(label="GST", rate=D("5"), amount=D("19.05")), Tax(label="PST", rate=D("7"), amount=pst)],
        total=total, tax_included=False, amount_paid=D("100.00"), balance_due=total - D("100.00"),
    )


def results():
    docs = (("good.pdf", make()), ("wrong_total.pdf", make(total=D("541.72"))),
            ("wrong_line.pdf", make(second_amount=D("163.00"))), ("wrong_tax.pdf", make(pst=D("62.67"))))
    return [Result(name, doc, review(doc, today=TODAY)) for name, doc in docs]


def colour(cell):
    return cell.fill.fgColor.rgb[-6:] if cell.fill.fill_type else None


def column(sheet, title_start):
    for cell in sheet[1]:
        if str(cell.value).startswith(title_start):
            return cell.column
    raise AssertionError(title_start)


def test_headers_say_what_each_number_is(tmp_path):
    docs = load_workbook(write_excel(results(), tmp_path / "out.xlsx"))["Documents"]
    titles = [c.value for c in docs[1]]
    assert "Invoice / receipt number" in titles
    assert "Subtotal (lines, before discounts and tax)" in titles
    assert "Tax total (all taxes)" in titles and "Tax details (each tax as printed)" in titles
    assert "Total (final amount of the document)" in titles and "Balance due" in titles


def test_documents_sheet_colours_only_what_is_flagged(tmp_path):
    book = load_workbook(write_excel(results(), tmp_path / "out.xlsx"))
    assert book.sheetnames == ["Documents", "Lines", "Taxes and charges"]
    docs = book["Documents"]
    total, state, why = column(docs, "Total ("), column(docs, "Status"), column(docs, "Reasons")
    tax_total, tax_detail = column(docs, "Tax total"), column(docs, "Tax details")

    assert docs.cell(2, state).value == "OK" and docs.cell(2, why).value in (None, "")
    assert all(colour(c) is None for c in docs[2])
    assert docs.cell(2, tax_total).value == 45.72
    assert docs.cell(2, tax_detail).value == "GST 5%: 19.05; PST 7%: 26.67"
    assert docs.cell(2, total).value == 441.72 and docs.cell(2, total).number_format == "#,##0.00"

    assert docs.cell(3, state).value == "Check" and colour(docs.cell(3, state)) == RED
    assert colour(docs.cell(3, total)) == RED and "541.72" in docs.cell(3, why).value
    assert colour(docs.cell(3, tax_total)) is None

    assert colour(docs.cell(5, tax_total)) == RED and colour(docs.cell(5, tax_detail)) == RED   # wrong_tax.pdf


def test_lines_and_breakdown_sheets(tmp_path):
    book = load_workbook(write_excel(results(), tmp_path / "out.xlsx"))
    lines = book["Lines"]
    amount = column(lines, "Amount")
    rows = {(r[0].value, r[1].value): r for r in lines.iter_rows(min_row=2)}
    assert len(rows) == 8
    assert rows[("good.pdf", 1)][2].value == "Materials"
    assert colour(rows[("wrong_line.pdf", 2)][amount - 1]) == RED
    assert colour(rows[("wrong_line.pdf", 1)][amount - 1]) is None
    assert "Line 2" in rows[("wrong_line.pdf", 2)][-1].value

    extras = book["Taxes and charges"]
    rows = [[c.value for c in r] for r in extras.iter_rows(min_row=2) if r[0].value == "good.pdf"]
    assert [r[1] for r in rows] == ["Section subtotal", "Section subtotal", "Charge", "Tax", "Tax"]
    assert [r[2] for r in rows] == ["Materials", "Labour", "Delivery", "GST", "PST"]
    flagged = [r for r in extras.iter_rows(min_row=2) if colour(r[4]) == RED]
    assert {(r[0].value, r[2].value) for r in flagged} == {("wrong_line.pdf", "Labour"), ("wrong_tax.pdf", "PST")}


def test_csv_has_one_row_per_document(tmp_path):
    path = write_csv(results(), tmp_path / "out.csv")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0][:2] == ["File", "Status"] and len(rows) == 5
    assert [r[1] for r in rows[1:]] == ["OK", "Check", "Check", "Check"]


def test_a_credit_note_and_an_unchecked_document_are_shown_as_such(tmp_path):
    credit = make().model_copy(update={"is_credit_note": True})
    odd = make().model_copy(update={"outside_this_version": ["handwritten changes to the total"]})
    rows = [Result("credit.pdf", credit, review(credit, today=TODAY)), Result("odd.pdf", odd, review(odd, today=TODAY))]
    docs = load_workbook(write_excel(rows, tmp_path / "out.xlsx"))["Documents"]
    kind, state, why = column(docs, "Type"), column(docs, "Status"), column(docs, "Reasons")
    assert docs.cell(2, kind).value == "credit note"
    assert docs.cell(3, state).value == "Check" and colour(docs.cell(3, state)) == RED
    assert "handwritten changes to the total" in docs.cell(3, why).value
