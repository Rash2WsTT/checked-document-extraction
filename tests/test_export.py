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
    for cell in sheet[2 if sheet.title == "Documents" else 1]:      # Documents: row 1 counts the results
        if str(cell.value).startswith(title_start):
            return cell.column
    raise AssertionError(title_start)


def test_headers_say_what_each_number_is(tmp_path):
    docs = load_workbook(write_excel(results(), tmp_path / "out.xlsx"))["Documents"]
    titles = [c.value for c in docs[2]]
    assert "Invoice / receipt number" in titles
    assert "Subtotal (lines, before discounts and tax)" in titles
    assert "Tax total (all taxes)" in titles and "Tax details (each tax as printed)" in titles
    assert "Total (final amount of the document)" in titles and "Balance due" in titles


def test_documents_sheet_colours_only_what_is_flagged(tmp_path):
    book = load_workbook(write_excel(results(), tmp_path / "out.xlsx"))
    assert book.sheetnames == ["Documents", "Better picture needed", "Lines", "Taxes and charges", "Rounded values",
                               "How to read this file"]
    assert book["Documents"].cell(1, 1).value == "4 documents: 1 OK, 3 to check."
    assert book["Better picture needed"].cell(2, 1).value == "No picture was turned away."
    assert "No such value was found on the document" in " ".join(str(c.value) for c in book["How to read this file"]["B"])
    assert "none found" in [c.value for c in book["Documents"][3]]      # a cell with no value says why
    assert "No amount was rounded" in book["Rounded values"].cell(2, 1).value
    docs = book["Documents"]
    total, state, why = column(docs, "Total ("), column(docs, "Status"), column(docs, "Reasons")
    tax_total, tax_detail = column(docs, "Tax total"), column(docs, "Tax details")

    assert docs.cell(3, state).value == "OK" and docs.cell(3, why).value in (None, "")
    assert all(colour(c) is None for c in docs[3])
    assert docs.cell(3, tax_total).value == 45.72
    assert docs.cell(3, tax_detail).value == "GST 5%: 19.05; PST 7%: 26.67"
    assert docs.cell(3, total).value == 441.72 and docs.cell(3, total).number_format == "#,##0.00"

    assert docs.cell(4, state).value == "Check" and colour(docs.cell(4, state)) == RED
    assert colour(docs.cell(4, total)) == RED and "541.72" in docs.cell(4, why).value
    assert colour(docs.cell(4, tax_total)) is None

    assert colour(docs.cell(6, tax_total)) == RED and colour(docs.cell(6, tax_detail)) == RED   # wrong_tax.pdf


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
    assert docs.cell(3, kind).value == "credit note"
    assert docs.cell(4, state).value == "Check" and colour(docs.cell(4, state)) == RED
    assert "handwritten changes to the total" in docs.cell(4, why).value


def odd_decimals():
    """An invoice printed with a four-decimal unit price and three-decimal amounts."""
    doc = ExtractedDocument(
        doc_type="invoice", supplier_name="Saltmarsh Packaging", document_number="INV-3003",
        issue_date=date(2026, 9, 9), currency="USD",
        line_items=[LineItem(description="Cable ties", quantity=D("1000"), unit_price=D("0.0125"), amount=D("12.50")),
                    LineItem(description="Labels", quantity=D("3"), unit_price=D("0.415"), amount=D("1.245"))],
        subtotal=D("13.745"), taxes=[Tax(label="GST", rate=D("10"), amount=D("1.375"))],
        total=D("15.12"), tax_included=False,
    )
    return [Result("odd.pdf", doc, review(doc, today=TODAY))]


def test_amounts_with_two_decimals_or_fewer_are_never_rounded(tmp_path):
    book = load_workbook(write_excel(results(), tmp_path / "out.xlsx"))
    docs = book["Documents"]
    assert docs.cell(3, column(docs, "Total (")).value == 441.72
    assert docs.cell(3, column(docs, "Tax total")).value == 45.72
    assert book["Rounded values"].max_row == 2 and "No amount was rounded" in book["Rounded values"].cell(2, 1).value


def test_more_than_two_decimals_is_shown_to_two_and_the_printed_value_is_kept(tmp_path):
    rows = odd_decimals()
    assert rows[0].flags == []                                   # the checks used the amounts as printed
    book = load_workbook(write_excel(rows, tmp_path / "out.xlsx"))
    docs, lines, kept = book["Documents"], book["Lines"], book["Rounded values"]
    assert docs.cell(3, column(docs, "Subtotal")).value == 13.75           # 13.745, a half goes up
    assert docs.cell(3, column(docs, "Tax total")).value == 1.38           # 1.375
    assert docs.cell(3, column(docs, "Total (")).value == 15.12            # two decimals: untouched
    assert docs.cell(3, column(docs, "Tax details")).value == "GST 10%: 1.38"
    assert lines.cell(2, column(lines, "Unit price")).value == 0.0125      # unit price stays as printed
    assert lines.cell(3, column(lines, "Amount")).value == 1.25            # 1.245
    record = {(r[1].value, r[2].value): (r[3].value, r[4].value) for r in kept.iter_rows(min_row=2)}
    assert record[("Documents", "Subtotal (lines, before discounts and tax)")] == ("13.745", "13.75")
    assert record[("Lines", "Line 2: Amount")] == ("1.245", "1.25")
    assert record[("Taxes and charges", "Tax: GST")] == ("1.375", "1.38")
    assert ("Documents", "Total (final amount of the document)") not in record
    assert len(record) == 4                                      # subtotal, tax total, one line, one tax row


def test_whole_numbers_when_the_customer_asks_and_both_values_are_kept(tmp_path):
    book = load_workbook(write_excel(results()[:1], tmp_path / "out.xlsx", decimals=0))
    docs, kept = book["Documents"], book["Rounded values"]
    total = docs.cell(3, column(docs, "Total ("))
    assert total.value == 442 and total.number_format == "#,##0"           # 441.72
    assert docs.cell(3, column(docs, "Subtotal")).value == 381             # 381.00 is already whole
    assert docs.cell(3, column(docs, "Tax details")).value == "GST 5%: 19; PST 7%: 27"
    record = {(r[1].value, r[2].value): (r[3].value, r[4].value) for r in kept.iter_rows(min_row=2)}
    assert record[("Documents", "Total (final amount of the document)")] == ("441.72", "442")
    assert record[("Taxes and charges", "Tax: PST")] == ("26.67", "27")
    assert ("Documents", "Subtotal (lines, before discounts and tax)") not in record


def test_csv_gets_a_second_file_only_when_something_was_rounded(tmp_path):
    write_csv(results(), tmp_path / "plain.csv")
    assert not (tmp_path / "plain_rounded_values.csv").exists()
    write_csv(odd_decimals(), tmp_path / "odd.csv")
    with (tmp_path / "odd_rounded_values.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0][3].startswith("As printed") and len(rows) == 5
