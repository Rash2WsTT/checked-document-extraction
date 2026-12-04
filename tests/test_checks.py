from datetime import date
from decimal import Decimal as D

from checked_extraction.checks import check_numbers_printed, printed_on_page, review, status
from checked_extraction.schema import Adjustment, ExtractedDocument, LineItem, Section, Tax

TODAY = date(2026, 12, 3)


def invoice(**changes):
    doc = ExtractedDocument(
        doc_type="invoice", supplier_name="Larkfield Office Supplies", document_number="INV-1001",
        issue_date=date(2026, 11, 2), due_date=date(2026, 12, 2), currency="USD",
        line_items=[
            LineItem(description="A4 copy paper", quantity=D("10"), unit_price=D("24.50"), amount=D("245.00")),
            LineItem(description="Black toner", quantity=D("2"), unit_price=D("68.00"), amount=D("136.00")),
        ],
        subtotal=D("381.00"), taxes=[Tax(label="GST", rate=D("10"), amount=D("38.10"))],
        total=D("419.10"), tax_included=False,
    )
    return doc.model_copy(update=changes)


def codes(doc, **kw):
    return [f.code for f in review(doc, today=TODAY, **kw)]


def test_correct_invoice_is_ok():
    flags = review(invoice(), today=TODAY)
    assert flags == [] and status(flags) == "OK"


def test_wrong_total_is_flagged_with_a_plain_reason():
    flags = review(invoice(total=D("869.10")), today=TODAY)
    assert [f.code for f in flags] == ["total_mismatch"]
    assert flags[0].field == "total"
    assert "419.10" in flags[0].reason and "869.10" in flags[0].reason and "450.00" in flags[0].reason
    assert status(flags) == "Check"


def test_wrong_line_amount_names_the_line():
    doc = invoice()
    doc.line_items[1].amount = D("163.00")          # two digits swapped
    flags = review(doc, today=TODAY)
    assert "line_mismatch" in [f.code for f in flags]
    assert any(f.field == "line_items[2].amount" for f in flags)
    assert "subtotal_mismatch" in [f.code for f in flags]   # the lines no longer add up either


def test_discount_on_a_line_is_taken_off_that_line():
    doc = invoice()
    doc.line_items[0].discount = D("24.50")
    doc.line_items[0].amount = D("220.50")
    doc = doc.model_copy(update={"subtotal": D("356.50"), "taxes": [Tax(label="GST", rate=D("10"), amount=D("35.65"))],
                                 "total": D("392.15")})
    assert codes(doc) == []
    doc.line_items[0].amount = D("245.00")          # discount printed but not taken off
    assert "line_mismatch" in codes(doc)


def test_wrong_subtotal_is_flagged():
    assert "subtotal_mismatch" in codes(invoice(subtotal=D("318.00")))


def test_wrong_tax_amount_is_flagged():
    found = codes(invoice(taxes=[Tax(label="GST", rate=D("10"), amount=D("83.10"))]))
    assert "total_mismatch" in found and "tax_rate_mismatch" in found


def test_two_taxes_are_both_counted():
    two = [Tax(label="GST", rate=D("5"), amount=D("19.05")), Tax(label="PST", rate=D("7"), amount=D("26.67"))]
    assert codes(invoice(taxes=two, total=D("426.72"))) == []
    assert codes(invoice(taxes=two, total=D("400.05"))) == ["total_mismatch"]      # PST left out of the total


def test_a_tax_without_a_printed_rate_is_only_checked_through_the_total():
    assert codes(invoice(taxes=[Tax(label="Tax", amount=D("38.10"))])) == []


def test_withholding_tax_is_taken_off():
    taxes = [Tax(label="VAT", rate=D("10"), amount=D("38.10")),
             Tax(label="Withholding tax", rate=D("2"), amount=D("7.62"), withheld=True)]
    assert codes(invoice(taxes=taxes, total=D("411.48"))) == []                    # 381.00 + 38.10 - 7.62


def test_document_discount_and_delivery_charge():
    doc = invoice(discounts=[Adjustment(label="Discount 5%", amount=D("19.05"))],
                  charges=[Adjustment(label="Delivery", amount=D("15.00"))],
                  taxes=[Tax(label="GST", rate=D("10"), amount=D("36.20"))],       # on 361.95, delivery not taxed
                  total=D("413.15"))
    assert codes(doc) == []
    taxed_delivery = doc.model_copy(update={"taxes": [Tax(label="GST", rate=D("10"), amount=D("37.70"))],
                                            "total": D("414.65")})                 # on 376.95, delivery taxed
    assert codes(taxed_delivery) == []


def test_sections_must_add_up_and_feed_the_subtotal():
    doc = invoice()
    doc.line_items[0].section, doc.line_items[1].section = "Materials", "Labour"
    good = [Section(name="Materials", subtotal=D("245.00")), Section(name="Labour", subtotal=D("136.00"))]
    assert codes(doc.model_copy(update={"sections": good})) == []
    bad = [Section(name="Materials", subtotal=D("254.00")), Section(name="Labour", subtotal=D("136.00"))]
    flags = review(doc.model_copy(update={"sections": bad}), today=TODAY)
    assert [f.code for f in flags] == ["section_mismatch", "sections_total_mismatch"]
    assert flags[0].field == "sections[1].subtotal" and "Materials" in flags[0].reason


def test_deposit_and_balance_due():
    assert codes(invoice(amount_paid=D("100.00"), balance_due=D("319.10"))) == []
    assert codes(invoice(amount_paid=D("100.00"), balance_due=D("391.10"))) == ["balance_mismatch"]


def test_receipt_with_tax_inside_the_prices_is_ok():
    doc = ExtractedDocument(
        doc_type="receipt", supplier_name="Juniper Lane Cafe", issue_date=date(2026, 6, 1),
        line_items=[LineItem(description="Coffee beans", quantity=D("1"), unit_price=D("16.40"), amount=D("16.40"))],
        subtotal=D("16.40"), taxes=[Tax(label="VAT", rate=D("10"), amount=D("1.49"))], total=D("16.40"),
        tax_included=True,
    )
    assert codes(doc) == []
    assert codes(doc.model_copy(update={"tax_included": None})) == []      # not stated: either reading is accepted
    assert codes(doc.model_copy(update={"tax_included": False})) == ["total_mismatch"]
    wrong = review(doc.model_copy(update={"taxes": [Tax(label="VAT", rate=D("10"), amount=D("1.94"))]}), today=TODAY)
    assert [f.code for f in wrong] == ["tax_rate_mismatch"] and "inside prices of 16.40 would be 1.49" in wrong[0].reason
    with_service = doc.model_copy(update={"charges": [Adjustment(label="Service charge 10%", amount=D("1.64"))],
                                          "total": D("18.04")})
    assert codes(with_service) == []


def mixed_rates(**changes):
    doc = invoice(taxes=[Tax(label="VAT", rate=D("20"), amount=D("49.00")), Tax(label="VAT", rate=D("5"), amount=D("6.80"))],
                  total=D("436.80"))
    doc.line_items[0].tax_rate, doc.line_items[1].tax_rate = D("20"), D("5")       # 245.00 at 20%, 136.00 at 5%
    return doc.model_copy(update=changes)


def test_different_tax_rates_on_different_lines():
    assert codes(mixed_rates()) == []
    wrong = review(mixed_rates(taxes=[Tax(label="VAT", rate=D("20"), amount=D("49.00")),
                                      Tax(label="VAT", rate=D("5"), amount=D("8.60"))], total=D("438.60")), today=TODAY)
    assert [f.code for f in wrong] == ["tax_rate_mismatch"] and wrong[0].field == "taxes[2].amount"
    assert "5% on the lines taxed at that rate (136.00 together) would be 6.80" in wrong[0].reason


def test_credit_note_with_negative_amounts():
    doc = invoice(is_credit_note=True, due_date=None, subtotal=D("-381.00"),
                  taxes=[Tax(label="GST", rate=D("10"), amount=D("-38.10"))], total=D("-419.10"))
    for line, amount in zip(doc.line_items, (D("-245.00"), D("-136.00"))):
        line.unit_price, line.amount = -line.unit_price, amount
    assert codes(doc) == []
    assert codes(doc.model_copy(update={"total": D("-491.10")})) == ["total_mismatch"]
    page = "A4 copy paper 10 -24.50 -245.00 Black toner 2 -68.00 -136.00 Subtotal -381.00 GST 10% -38.10 Total -419.10"
    assert check_numbers_printed(doc, page) == []


def test_ok_is_never_given_when_nothing_could_be_checked():
    bare = ExtractedDocument(doc_type="receipt", supplier_name="Juniper Lane Cafe", issue_date=date(2026, 6, 1),
                             total=D("16.40"))
    flags = review(bare, today=TODAY)
    assert [f.code for f in flags] == ["not_checked"] and status(flags) == "Check"
    assert "could not be checked" in flags[0].reason


def test_something_this_version_does_not_read_sends_the_document_to_a_person():
    flags = review(invoice(outside_this_version=["a second currency (EUR) next to USD"]), today=TODAY)
    assert [f.code for f in flags] == ["not_checked"] and flags[0].field == "document"
    assert "a second currency (EUR) next to USD" in flags[0].reason and status(flags) == "Check"


def test_printed_rounding_adjustment_is_respected():
    doc = invoice(taxes=[], rounding=D("-0.02"), total=D("380.98"))
    assert codes(doc) == []


def test_one_cent_of_rounding_is_tolerated_but_not_more():
    assert codes(invoice(total=D("419.11"))) == []
    assert codes(invoice(total=D("419.12"))) == ["total_mismatch"]


def test_dates():
    assert codes(invoice(due_date=date(2026, 10, 1))) == ["due_before_issue"]
    assert codes(invoice(issue_date=date(2027, 3, 1), due_date=None)) == ["date_in_future"]
    assert codes(invoice(issue_date=date(1926, 11, 2), due_date=None)) == ["date_too_old"]


def test_unknown_currency_and_missing_fields():
    assert codes(invoice(currency="XQZ")) == ["currency_unknown"]
    assert codes(invoice(currency="$")) == [] and codes(invoice(currency="Rs.")) == []      # printed as a symbol
    assert codes(invoice(currency="lkr")) == []
    missing = codes(invoice(document_number=None, total=None))
    assert missing.count("missing") == 2
    assert "missing" in codes(invoice(line_items=[], subtotal=None, taxes=[], total=D("10.00")))


def test_a_number_is_found_however_the_page_writes_it():
    page = "Total 1,234.50  Netto 1.234,50  Qty 2  15.00 30.00  CHF 1'200.00  Preis 12,5"
    for n in ("1234.50", "2", "15.00", "30.00", "1200.00", "12.5", "-15.00"):
        assert printed_on_page(D(n), page), n
    assert not printed_on_page(D("1243.50"), page) and not printed_on_page(D("31.00"), page)


def test_numbers_stuck_together_in_the_pdf_text_are_still_found():
    # what a PDF's stored text really looked like on 5 Dec 2026: the amount 44.28 and the discount 4.92, glued
    page = "Coffee beans, 1 kg 3 16.40 44.284.92\nSubtotal 1,299.68"
    for n in ("44.28", "4.92", "16.40", "1299.68"):
        assert printed_on_page(D(n), page), n
    assert not printed_on_page(D("44.82"), page)


def test_a_number_that_is_not_on_the_page_is_flagged():
    page = "A4 copy paper 10 24.50 245.00 Black toner 2 68.00 136.00 Subtotal 381.00 GST 10% 38.10 Total 419.10"
    assert check_numbers_printed(invoice(), page) == []
    flags = check_numbers_printed(invoice(total=D("491.10")), page)
    assert [f.field for f in flags] == ["total"] and flags[0].code == "not_printed"
    flags = check_numbers_printed(invoice(taxes=[Tax(label="GST", rate=D("10"), amount=D("31.80"))]), page)
    assert [f.field for f in flags] == ["taxes[1].amount"]
