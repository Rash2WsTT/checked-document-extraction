"""Sample documents of invented businesses, made by program.

Because the program writes every number, the right answers are known exactly.
Some samples carry one mistake put in on purpose (a planted error), to measure
how often the checks catch an error. Every business and person here is made up.

The samples vary the way real documents do: one tax or two, lines grouped in
sections with their own subtotals, a discount on a line or on the whole
document, a delivery charge, a deposit already paid, different tax rates on
different lines, a credit note with negative amounts, a long invoice that runs
over two pages with "carried forward" and "brought forward" lines.

The answers hold only what is printed. An invoice in these samples does not
say in words whether its prices include tax, so that answer is left empty; a
receipt prints "Prices include ...", so there it is filled in.

make_scans turns a set of these clean PDFs into what a scanner or a phone
camera would give: tilted, soft, grainy pictures with no text stored inside.
It has three levels: 1 is an ordinary scan or photo, 2 is a poor one that a
person reads with effort, 3 is too poor for a person to read with confidence.
Level 2 shows where reading starts to go wrong. Level 3 shows what the tool
does with a page nobody can read: the only right result there is that nothing
wrong is marked OK.

Needs the reportlab package, and pypdfium2 for the scans (only for making
samples, not for using the tool).
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Optional

from .rounding import cents
from .schema import Adjustment, ExtractedDocument, LineItem, Section, Tax

CENT = Decimal("0.01")
ZERO = Decimal("0")

SUPPLIERS = [
    ("Larkfield Office Supplies", "14 Quarry Lane, Larkfield"),
    ("Brindle & Moss Hardware", "7 Tanner Row, Brindle Bay"),
    ("Tidewater Print Co.", "92 Harbour Walk, Tidewater"),
    ("Oakline Electrical", "3 Foundry Street, Oakline"),
    ("Juniper Lane Cafe", "21 Juniper Lane, Westmere"),
    ("Copperhill Cleaning Services", "58 Mill Road, Copperhill"),
    ("Saltmarsh Packaging", "Unit 4, Saltmarsh Trading Park"),
    ("Fernbank Garden Centre", "110 Orchard Way, Fernbank"),
]
CUSTOMERS = ["Hollowbrook Dental", "Pinecrest Motors", "Ashdown Bakery", "Redfern Studio", "Marlow & Finch Ltd"]
ITEMS = [
    ("A4 copy paper, 5 reams", "24.50"), ("Black toner cartridge", "68.00"), ("Desk lamp, LED", "31.90"),
    ("Cable ties, pack of 100", "4.75"), ("Extension lead, 5 m", "18.20"), ("Wall paint, 10 L", "42.00"),
    ("Business cards, 500", "55.00"), ("Coffee beans, 1 kg", "16.40"), ("Cleaning visit, 2 hours", "60.00"),
    ("Cardboard boxes, pack of 25", "27.30"), ("Potting compost, 50 L", "9.95"), ("Safety gloves, pair", "6.80"),
    ("Printer service call", "85.00"), ("Whiteboard markers, set of 8", "7.60"), ("Hand soap refill, 5 L", "12.25"),
]
CURRENCIES = ["USD", "EUR", "GBP", "AUD", "CAD", "SGD"]
SECTION_NAMES = [("Goods", "Services"), ("Materials", "Labour"), ("Office", "Workshop")]
SINGLE_TAXES = [("VAT", "20"), ("VAT", "15"), ("GST", "10"), ("GST", "5"), ("Sales tax", "8")]
PLANTS = ("wrong_total", "wrong_line", "wrong_subtotal", "wrong_tax", "wrong_section", "wrong_balance")


@dataclass
class Sample:
    file_name: str
    truth: ExtractedDocument          # exactly what is printed on the page
    planted: Optional[str] = None     # which mistake was put in, if any
    layout: str = "A"
    address: str = ""
    customer: str = ""


def _q(value: Decimal) -> Decimal:
    return cents(value)


def _lines(rng: random.Random, count: int) -> list[LineItem]:
    picks = rng.sample(ITEMS, count) if count <= len(ITEMS) else [rng.choice(ITEMS) for _ in range(count)]
    lines = []
    for description, price in picks:
        quantity, unit_price = Decimal(rng.randint(1, 12)), Decimal(price)
        lines.append(LineItem(description=description, quantity=quantity, unit_price=unit_price,
                              amount=_q(quantity * unit_price)))
    return lines


def _mixed_rate_invoice(rng, supplier, issue, currency) -> ExtractedDocument:
    """An invoice where each line has its own tax rate, and one tax line per rate."""
    lines = _lines(rng, rng.randint(3, 7))
    high, low = rng.choice([("20", "5"), ("20", "0"), ("15", "0"), ("10", "5")])
    for i, line in enumerate(lines):
        line.tax_rate = Decimal(high if i % 2 == 0 else low)
    subtotal = sum((l.amount for l in lines), ZERO)
    taxes = []
    for rate in (Decimal(high), Decimal(low)):
        on = sum((l.amount for l in lines if l.tax_rate == rate), ZERO)
        taxes.append(Tax(label="VAT", rate=rate, amount=_q(on * rate / 100)))
    return ExtractedDocument(
        doc_type="invoice", supplier_name=supplier, document_number=f"INV-{rng.randint(1000, 9999)}",
        issue_date=issue, due_date=issue + timedelta(days=30), currency=currency, line_items=lines,
        subtotal=subtotal, taxes=taxes, total=subtotal + sum((t.amount for t in taxes), ZERO), tax_included=None)


def _credit_note(rng, supplier, issue, currency) -> ExtractedDocument:
    """Money given back: quantities stay positive, amounts are printed as negative numbers."""
    lines = _lines(rng, rng.randint(1, 3))
    for line in lines:
        line.unit_price = -line.unit_price
        line.amount = -line.amount
    subtotal = sum((l.amount for l in lines), ZERO)
    label, rate = rng.choice(SINGLE_TAXES)
    tax = Tax(label=label, rate=Decimal(rate), amount=_q(subtotal * Decimal(rate) / 100))
    return ExtractedDocument(
        doc_type="invoice", is_credit_note=True, supplier_name=supplier,
        document_number=f"CN-{rng.randint(1000, 9999)}", issue_date=issue, currency=currency, line_items=lines,
        subtotal=subtotal, taxes=[tax], total=subtotal + tax.amount, tax_included=None)


def build_document(rng: random.Random, doc_type: str) -> tuple[ExtractedDocument, str, str]:
    """A document whose numbers are all correct."""
    supplier, address = rng.choice(SUPPLIERS)
    issue = date(2026, 1, 1) + timedelta(days=rng.randint(0, 300))
    currency = rng.choice(CURRENCIES)

    if doc_type == "receipt":
        lines = _lines(rng, rng.randint(1, 6))
        goods = sum((l.amount for l in lines), ZERO)
        label, rate = rng.choice(SINGLE_TAXES)
        rate = Decimal(rate)
        charges = [Adjustment(label="Service charge 10%", amount=_q(goods / 10))] if rng.random() < 0.3 else []
        doc = ExtractedDocument(
            doc_type="receipt", supplier_name=supplier, document_number=f"R-{rng.randint(10000, 99999)}",
            issue_date=issue, currency=currency, line_items=lines,
            subtotal=goods if charges else None,              # a short receipt prints no subtotal
            charges=charges,
            taxes=[Tax(label=label, rate=rate, amount=_q(goods * rate / (100 + rate)))],   # tax is inside the prices
            total=goods + sum((c.amount for c in charges), ZERO), tax_included=True)
        return doc, address, ""

    customer = rng.choice(CUSTOMERS)
    kind = rng.random()
    if kind < 0.12:
        return _mixed_rate_invoice(rng, supplier, issue, currency), address, customer
    if kind < 0.22:
        return _credit_note(rng, supplier, issue, currency), address, customer
    long_invoice = kind < 0.32                               # runs over two pages
    lines = _lines(rng, rng.randint(32, 40) if long_invoice else rng.randint(1, 8))
    if rng.random() < 0.2:                                   # a discount on one line
        line = rng.choice(lines)
        line.discount = _q(line.amount / 10)
        line.amount -= line.discount
    sections = []
    if len(lines) >= 3 and not long_invoice and rng.random() < 0.35:   # lines grouped under two headings
        first, second = rng.choice(SECTION_NAMES)
        cut = rng.randint(1, len(lines) - 1)
        for i, line in enumerate(lines):
            line.section = first if i < cut else second
        sections = [Section(name=n, subtotal=sum((l.amount for l in lines if l.section == n), ZERO))
                    for n in (first, second)]
    subtotal = sum((l.amount for l in lines), ZERO)
    discounts = [Adjustment(label="Less discount 5%", amount=_q(subtotal * Decimal("0.05")))] if rng.random() < 0.25 else []
    charges = [Adjustment(label="Delivery", amount=Decimal(rng.choice(["9.50", "15.00", "24.00"])))] \
        if rng.random() < 0.3 else []
    net = subtotal - sum((d.amount for d in discounts), ZERO)
    taxable = net + sum((c.amount for c in charges), ZERO) if rng.random() < 0.5 else net
    scheme = rng.random()
    if scheme < 0.6:
        label, rate = rng.choice(SINGLE_TAXES)
        taxes = [Tax(label=label, rate=Decimal(rate), amount=_q(taxable * Decimal(rate) / 100))]
    elif scheme < 0.85:                                      # two taxes on the same amount
        taxes = [Tax(label="GST", rate=Decimal("5"), amount=_q(taxable * 5 / 100)),
                 Tax(label="PST", rate=Decimal("7"), amount=_q(taxable * 7 / 100))]
    else:
        taxes = []
    total = net + sum((c.amount for c in charges), ZERO) + sum((t.amount for t in taxes), ZERO)
    paid = balance = None
    if rng.random() < 0.25:                                  # a deposit already paid
        paid = _q(total * Decimal("0.3"))
        balance = total - paid
    doc = ExtractedDocument(
        doc_type="invoice", supplier_name=supplier, document_number=f"INV-{rng.randint(1000, 9999)}",
        issue_date=issue, due_date=issue + timedelta(days=rng.choice([14, 30, 45])), currency=currency,
        line_items=lines, sections=sections, subtotal=subtotal, discounts=discounts, charges=charges,
        taxes=taxes, total=total, tax_included=None, amount_paid=paid, balance_due=balance)
    return doc, address, customer


def plant_error(doc: ExtractedDocument, rng: random.Random, kind: Optional[str] = None) -> tuple[ExtractedDocument, str]:
    """Return a copy with one number changed on purpose, and the name of the mistake."""
    kind = kind or rng.choice(PLANTS)
    if kind == "wrong_tax" and not doc.taxes:
        kind = "wrong_total"
    if kind == "wrong_section" and not doc.sections:
        kind = "wrong_line"
    if kind == "wrong_balance" and doc.balance_due is None:
        kind = "wrong_subtotal"
    if kind == "wrong_subtotal" and doc.subtotal is None:
        kind = "wrong_total"
    doc = doc.model_copy(deep=True)
    bump = Decimal(rng.choice(["0.10", "1.00", "9.00", "10.00", "100.00", "450.00"]))
    if kind == "wrong_total":
        doc.total += bump
    elif kind == "wrong_line":
        doc.line_items[rng.randrange(len(doc.line_items))].amount += bump
    elif kind == "wrong_subtotal":
        doc.subtotal += bump
    elif kind == "wrong_tax":
        doc.taxes[rng.randrange(len(doc.taxes))].amount += bump
    elif kind == "wrong_section":
        doc.sections[rng.randrange(len(doc.sections))].subtotal += bump
    elif kind == "wrong_balance":
        doc.balance_due += bump
    return doc, kind


def _fmt(value: Decimal) -> str:
    return f"{value:,.2f}"


def _pct(rate: Decimal) -> str:
    return f"{rate.normalize():f}%"


def _date_text(d: date, style: int) -> str:
    return [d.isoformat(), f"{d.day} {d:%B %Y}", f"{d:%d-%b-%Y}"][style % 3]


def _render_receipt(sample: Sample, path: Path) -> None:
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    doc = sample.truth
    width, height = 80 * mm, (105 + 9 * len(doc.line_items)) * mm
    c = canvas.Canvas(str(path), pagesize=(width, height))
    left, right, y = 5 * mm, width - 5 * mm, height - 10 * mm
    c.setFont("Helvetica-Bold", 11); c.drawCentredString(width / 2, y, doc.supplier_name); y -= 5 * mm
    c.setFont("Helvetica", 8); c.drawCentredString(width / 2, y, sample.address); y -= 8 * mm
    c.drawString(left, y, f"Receipt {doc.document_number}")
    c.drawRightString(right, y, _date_text(doc.issue_date, len(doc.line_items))); y -= 7 * mm
    for line in doc.line_items:
        c.drawString(left, y, line.description[:34]); y -= 3.5 * mm
        c.drawString(left + 3 * mm, y, f"{line.quantity:f} x {_fmt(line.unit_price)}")
        c.drawRightString(right, y, _fmt(line.amount)); y -= 5 * mm
    y -= 2 * mm
    if doc.charges:
        c.drawString(left, y, "Subtotal"); c.drawRightString(right, y, _fmt(doc.subtotal)); y -= 4.5 * mm
        for charge in doc.charges:
            c.drawString(left, y, charge.label); c.drawRightString(right, y, _fmt(charge.amount)); y -= 4.5 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(left, y, f"TOTAL {doc.currency}"); c.drawRightString(right, y, _fmt(doc.total)); y -= 5 * mm
    c.setFont("Helvetica", 8)
    for tax in doc.taxes:
        c.drawString(left, y, f"Prices include {tax.label} {_pct(tax.rate)}")
        c.drawRightString(right, y, _fmt(tax.amount)); y -= 4.5 * mm
    y -= 4 * mm
    c.drawCentredString(width / 2, y, "Sample document. This business is invented.")
    c.save()


def render_pdf(sample: Sample, path: Path) -> None:
    """Draw the document as a PDF. A long invoice runs over two pages."""
    doc = sample.truth
    if doc.doc_type == "receipt":
        _render_receipt(sample, path)
        return
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    width, height = A4
    c = canvas.Canvas(str(path), pagesize=A4)
    right, left = width - 20 * mm, 20 * mm
    title, subtotal_label, total_label = {"A": ("INVOICE", "Subtotal", "Total"),
                                          "B": ("TAX INVOICE", "Net amount", "Invoice total")}[sample.layout]
    if doc.is_credit_note:
        title, total_label = "CREDIT NOTE", "Total credit"
    y = height - 25 * mm
    c.setFont("Helvetica-Bold", 16)
    if sample.layout == "A":
        c.drawString(left, y, doc.supplier_name); c.drawRightString(right, y, title)
        c.setFont("Helvetica", 9); c.drawString(left, y - 5 * mm, sample.address)
    else:
        c.drawString(left, y, title); c.drawRightString(right, y, doc.supplier_name)
        c.setFont("Helvetica", 9); c.drawRightString(right, y - 5 * mm, sample.address)
    y -= 18 * mm
    c.setFont("Helvetica", 10)
    style = len(doc.line_items) + (0 if sample.layout == "A" else 1)
    word = "Credit note" if doc.is_credit_note else "Invoice"
    header = [(f"{word} number", doc.document_number), (f"{word} date", _date_text(doc.issue_date, style))]
    if doc.due_date is not None:
        header.append(("Due date", _date_text(doc.due_date, style)))
    if doc.payment_terms:
        header.append(("Payment terms", doc.payment_terms))
    header += [("Bill to", sample.customer), ("Currency", doc.currency)]
    for label, value in header:
        c.drawString(left, y, f"{label}:"); c.drawString(left + 35 * mm, y, value); y -= 5.5 * mm
    y -= 6 * mm
    has_discount = any(l.discount for l in doc.line_items)
    has_rates = any(l.tax_rate is not None for l in doc.line_items)
    col_qty, col_price, col_extra = right - 85 * mm, right - 55 * mm, right - 27 * mm

    def table_head():
        nonlocal y
        c.setFont("Helvetica-Bold", 10)
        c.drawString(left, y, "Description"); c.drawRightString(col_qty, y, "Qty")
        c.drawRightString(col_price, y, "Unit price"); c.drawRightString(right, y, "Amount")
        if has_discount:
            c.drawRightString(col_extra, y, "Discount")
        elif has_rates:
            c.drawRightString(col_extra, y, "Tax rate")
        c.line(left, y - 2 * mm, right, y - 2 * mm); y -= 8 * mm

    table_head()
    running = ZERO

    def next_page():
        """The page is full: print the running total, start page 2 and bring the total over."""
        nonlocal y
        c.setFont("Helvetica-Oblique", 10)
        c.drawRightString(col_extra, y, "Carried forward"); c.drawRightString(right, y, _fmt(running))
        c.setFont("Helvetica", 8); c.drawString(left, 18 * mm, "Page 1 of 2. Sample document for testing.")
        c.showPage()
        y = height - 25 * mm
        c.setFont("Helvetica", 9)
        c.drawString(left, y, f"{doc.supplier_name}  -  {word} {doc.document_number}  -  page 2 of 2"); y -= 10 * mm
        table_head()
        c.setFont("Helvetica-Oblique", 10)
        c.drawRightString(col_extra, y, "Brought forward"); c.drawRightString(right, y, _fmt(running)); y -= 6.5 * mm

    def draw_line(line):
        nonlocal y, running
        if y < 35 * mm:
            next_page()
        c.setFont("Helvetica", 10)
        c.drawString(left, y, line.description); c.drawRightString(col_qty, y, f"{line.quantity:f}")
        c.drawRightString(col_price, y, _fmt(line.unit_price)); c.drawRightString(right, y, _fmt(line.amount))
        if line.discount:
            c.drawRightString(col_extra, y, _fmt(line.discount))
        elif line.tax_rate is not None:
            c.drawRightString(col_extra, y, _pct(line.tax_rate))
        running += line.amount
        y -= 6.5 * mm

    if doc.sections:
        for section in doc.sections:
            c.setFont("Helvetica-Bold", 10); c.drawString(left, y, section.name); y -= 6.5 * mm
            for line in doc.line_items:
                if line.section == section.name:
                    draw_line(line)
            c.setFont("Helvetica-Oblique", 10)
            c.drawRightString(col_extra, y, f"Subtotal {section.name}"); c.drawRightString(right, y, _fmt(section.subtotal))
            y -= 8 * mm
    else:
        for line in doc.line_items:
            draw_line(line)
    c.line(left, y + 2 * mm, right, y + 2 * mm); y -= 5 * mm
    c.setFont("Helvetica", 10)
    rows = [(subtotal_label, doc.subtotal)]
    rows += [(d.label, d.amount) for d in doc.discounts]
    rows += [(ch.label, ch.amount) for ch in doc.charges]
    rows += [(f"{t.label} {_pct(t.rate)}", t.amount) for t in doc.taxes]
    for label, value in rows:
        c.drawRightString(col_extra, y, label); c.drawRightString(right, y, _fmt(value)); y -= 6 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(col_extra, y, f"{total_label} ({doc.currency})"); c.drawRightString(right, y, _fmt(doc.total))
    y -= 7 * mm
    if doc.amount_paid is not None:
        c.setFont("Helvetica", 10)
        c.drawRightString(col_extra, y, "Deposit received"); c.drawRightString(right, y, _fmt(doc.amount_paid)); y -= 6 * mm
        c.setFont("Helvetica-Bold", 11)
        c.drawRightString(col_extra, y, "Balance due"); c.drawRightString(right, y, _fmt(doc.balance_due))
    c.setFont("Helvetica", 8)
    c.drawString(left, 18 * mm, "Sample document for testing. This business and this customer are invented.")
    c.save()


TERMS_WORDS = ("Net {days}", "{days} days", "Payment within {days} days")


def make_set(out_dir: Path | str, n_clean: int, n_planted: int, seed: int = 2026,
             receipt_share: float = 0.35, print_terms: bool = False) -> list[Sample]:
    """Write n_clean correct documents and n_planted documents with one planted error, plus truth.json.

    print_terms: invoices with a due date also print their payment terms ("Net 30"), worded three
    ways in turn. The documents are otherwise the same as without it.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    samples = []
    for i in range(n_clean + n_planted):
        doc_type = "receipt" if rng.random() < receipt_share else "invoice"
        doc, address, customer = build_document(rng, doc_type)
        if print_terms and doc.due_date is not None:
            doc.payment_terms = TERMS_WORDS[i % 3].format(days=(doc.due_date - doc.issue_date).days)
        planted = None
        if i >= n_clean:
            doc, planted = plant_error(doc, rng, PLANTS[(i - n_clean) % len(PLANTS)])
        name = f"{'planted' if planted else 'clean'}_{i + 1:04d}_{doc_type}.pdf"
        sample = Sample(name, doc, planted, layout=rng.choice("AB"), address=address, customer=customer)
        render_pdf(sample, out_dir / name)
        samples.append(sample)
    truth = [{"file": s.file_name, "planted": s.planted, "document": json.loads(s.truth.model_dump_json())}
             for s in samples]
    (out_dir / "truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
    return samples


# How bad a picture is made, by level and by kind. tilt in degrees either way; blur as a
# range of radii in dots; dots = how finely the page is turned into a picture (per inch);
# quality = how hard the JPG file is squeezed (lower is worse); grain and light as strengths.
WEAR = {
    (1, "scan"):  dict(tilt=2.0,  blur=(0.5, 0.9), dots=(130, 150, 170), quality=(45, 70), grain=0.10, contrast=(0.75, 0.92)),
    (1, "photo"): dict(tilt=5.0,  blur=(0.8, 1.3), dots=(110, 130),      quality=(45, 70), grain=0.14, contrast=(0.75, 0.92), light=70),
    (2, "scan"):  dict(tilt=4.0,  blur=(1.1, 1.5), dots=(100, 110, 120), quality=(25, 40), grain=0.16, contrast=(0.60, 0.78)),
    (2, "photo"): dict(tilt=9.0,  blur=(1.4, 1.9), dots=(90, 100),       quality=(20, 35), grain=0.20, contrast=(0.60, 0.78), light=110),
    (3, "scan"):  dict(tilt=6.0,  blur=(1.7, 2.1), dots=(80, 90),        quality=(12, 22), grain=0.22, contrast=(0.50, 0.65)),
    (3, "photo"): dict(tilt=14.0, blur=(2.0, 2.5), dots=(72, 80),        quality=(10, 18), grain=0.26, contrast=(0.50, 0.65), light=150),
}


def _worn(image, rng: random.Random, wear: dict):
    """One clean page picture -> the same page as a scanner or a phone would give it."""
    from PIL import Image, ImageChops, ImageEnhance, ImageFilter

    page = image.convert("L")
    page = page.rotate(rng.uniform(-wear["tilt"], wear["tilt"]), resample=Image.BICUBIC, expand=True, fillcolor=250)
    page = page.filter(ImageFilter.GaussianBlur(rng.uniform(*wear["blur"])))
    page = ImageEnhance.Contrast(page).enhance(rng.uniform(*wear["contrast"]))
    grain = Image.effect_noise(page.size, rng.uniform(10, 22))
    page = Image.blend(page, grain, wear["grain"])
    if "light" in wear:                                    # a phone: uneven light and a warm tone
        dark = 255 - wear["light"]
        shade = Image.linear_gradient("L").resize(page.size).point(lambda v: dark + v * wear["light"] // 255)
        if rng.random() < 0.5:
            shade = shade.transpose(Image.ROTATE_90).resize(page.size)
        page = ImageChops.multiply(page, shade)
        return Image.merge("RGB", (page, page.point(lambda v: v * 97 // 100), page.point(lambda v: v * 90 // 100)))
    return page.convert("RGB")


def make_scans(source_dir: Path | str, out_dir: Path | str, seed: int = 2026, level: int = 1) -> list[str]:
    """Turn every PDF of a sample set into a scan or a phone photo. The right answers stay the same.

    One-page documents become JPG pictures. Longer ones become a PDF made only
    of pictures, the way an office scanner saves them: no text is stored inside.
    level: 1 ordinary, 2 poor (readable with effort), 3 too poor for a person to read with confidence.
    """
    import pypdfium2 as pdfium

    if level not in (1, 2, 3):
        raise ValueError("level must be 1, 2 or 3")
    source_dir, out_dir = Path(source_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    truth, made = [], []
    for i, entry in enumerate(json.loads((source_dir / "truth.json").read_text(encoding="utf-8"))):
        kind = "scan" if i % 2 == 0 else "photo"
        wear = WEAR[(level, kind)]
        pdf = pdfium.PdfDocument(str(source_dir / entry["file"]))
        dots = rng.choice(wear["dots"])
        pages = [_worn(pdf[n].render(scale=dots / 72).to_pil(), rng, wear) for n in range(len(pdf))]
        pdf.close()
        stem = Path(entry["file"]).stem
        quality = rng.randint(*wear["quality"])
        if len(pages) == 1:
            name = f"{stem}_{kind}.jpg"
            pages[0].save(out_dir / name, quality=quality)
        else:
            name = f"{stem}_{kind}.pdf"
            pages[0].save(out_dir / name, save_all=True, append_images=pages[1:], resolution=dots, quality=quality)
        truth.append({**entry, "file": name})
        made.append(name)
    (out_dir / "truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
    return made


# The ladder: the same documents as pictures at chosen softness values, from clear to poor, to find
# where reading starts to go wrong. Everything except blur and fineness is kept at a middle wear.
LADDER_STEPS = (0.13, 0.16, 0.18, 0.20, 0.22, 0.25)
LADDER_WEAR = {
    "scan":  dict(tilt=3.0, quality=(35, 60), grain=0.13, contrast=(0.68, 0.88)),
    "photo": dict(tilt=7.0, quality=(30, 55), grain=0.17, contrast=(0.68, 0.88), light=90),
}


def make_ladder(source_dir: Path | str, out_dir: Path | str, steps=LADDER_STEPS, seed: int = 2026) -> list[dict]:
    """Every PDF of a sample set as one picture per step. The right answers stay the same.

    For each picture the fineness (dots per inch) is drawn at random, and the blur is then set so
    that the softness comes out near the step (softness is about 1.2 x the blur, in dots, divided
    by the height of a capital letter, in dots; see picture.py). Scans and phone photos alternate,
    so that every step has both and softness does not go hand in hand with either kind.
    Writes truth.json and ladder.json (how each picture was made). Returns the ladder entries.
    """
    import pypdfium2 as pdfium

    source_dir, out_dir = Path(source_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    truth, made = [], []
    for i, entry in enumerate(json.loads((source_dir / "truth.json").read_text(encoding="utf-8"))):
        points = 8 if entry["document"]["doc_type"] == "receipt" else 10     # size of the main text in the samples
        pdf = pdfium.PdfDocument(str(source_dir / entry["file"]))
        for j, step in enumerate(steps):
            kind = "scan" if (i + j) % 2 == 0 else "photo"         # every step gets scans and photos alike
            low, high = 1.3 / step, 3.1 / step                               # letter heights, in dots, that can reach this step
            dots = rng.randint(max(72, int(low * 100 / points) + 1), max(80, min(220, int(high * 100 / points))))
            letter = 0.72 * points * dots / 72
            blur = max((step * letter / 1.2) ** 2 - 1.0, 0.09) ** 0.5
            wear = dict(LADDER_WEAR[kind], blur=(blur, blur))
            pages = [_worn(pdf[n].render(scale=dots / 72).to_pil(), rng, wear) for n in range(len(pdf))]
            stem = f"{Path(entry['file']).stem}_step{round(step * 100):02d}_{kind}"
            quality = rng.randint(*wear["quality"])
            if len(pages) == 1:
                name = f"{stem}.jpg"
                pages[0].save(out_dir / name, quality=quality)
            else:
                name = f"{stem}.pdf"
                pages[0].save(out_dir / name, save_all=True, append_images=pages[1:], resolution=dots, quality=quality)
            truth.append({**entry, "file": name})
            made.append({"file": name, "from": entry["file"], "step": step, "kind": kind, "dots": dots,
                         "blur": round(blur, 2), "jpg_quality": quality})
        pdf.close()
    (out_dir / "truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
    (out_dir / "ladder.json").write_text(json.dumps(made, indent=1), encoding="utf-8")
    return made
