"""The checks. Plain arithmetic and rules in code; the AI model is never asked.

Every check returns flags. A flag names the field it is about, a short code,
and a reason in plain words that ends up in the Excel file next to the cell.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Optional

from .profiles import PROFILES, Profile
from .rounding import as_printed, cents
from .schema import ExtractedDocument

CENT = Decimal("0.01")

# ISO 4217 codes in common use. A code outside this list is flagged for a
# person to confirm; it is not treated as wrong.
CURRENCIES = frozenset(
    """AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL
    BSD BTN BWP BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP
    ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR
    IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD
    MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD
    OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP
    SLE SOS SRD SSP STN SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU
    UZS VES VND VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL""".split()
)


@dataclass(frozen=True)
class Flag:
    field: str      # for example "total" or "line_items[2].amount"
    code: str       # short machine name, for example "total_mismatch"
    reason: str     # plain words, shown to the person checking


def money(value: Decimal) -> str:
    """1240 -> '1,240.00'; 0.0125 stays '0.0125' (for the reasons shown to people)."""
    return as_printed(value)


def _close(a: Decimal, b: Decimal, tolerance: Decimal = CENT) -> bool:
    return abs(a - b) <= tolerance


def check_required(doc: ExtractedDocument, profile: Profile) -> list[Flag]:
    flags = []
    for name in profile.required:
        value = getattr(doc, name)
        if value is None or (isinstance(value, str) and not value.strip()):
            flags.append(Flag(name, "missing", f"{name.replace('_', ' ').capitalize()} was not found on the document."))
    if profile.needs_line_items and not doc.line_items:
        flags.append(Flag("line_items", "missing", "No lines were found on the document."))
    return flags


def _sum(values) -> Decimal:
    return sum((v for v in values if v is not None), Decimal("0"))


def check_line_math(doc: ExtractedDocument) -> list[Flag]:
    """Quantity x unit price, less any discount on the line, must equal the line amount."""
    flags = []
    for i, line in enumerate(doc.line_items, start=1):
        if line.quantity is None or line.unit_price is None or line.amount is None:
            continue
        gross = cents(line.quantity * line.unit_price)
        expected = gross - (line.discount or Decimal("0"))
        if _close(expected, line.amount):
            continue
        less = f" less a discount of {money(line.discount)}" if line.discount else ""
        flags.append(
            Flag(
                f"line_items[{i}].amount",
                "line_mismatch",
                f"Line {i}: {line.quantity.normalize():f} x {money(line.unit_price)}{less} is "
                f"{money(expected)} but the line says {money(line.amount)}.",
            )
        )
    return flags


def _lines_total(doc: ExtractedDocument) -> Optional[Decimal]:
    amounts = [line.amount for line in doc.line_items]
    if not amounts or any(a is None for a in amounts):
        return None
    return sum(amounts, Decimal("0"))


def check_sections(doc: ExtractedDocument) -> list[Flag]:
    """Where lines are grouped under headings: each group must add up to its own subtotal,
    and the group subtotals must add up to the subtotal of the document."""
    flags = []
    for i, section in enumerate(doc.sections, start=1):
        if section.subtotal is None:
            continue
        amounts = [l.amount for l in doc.line_items if l.section == section.name]
        if not amounts or any(a is None for a in amounts):
            continue
        lines = sum(amounts, Decimal("0"))
        if not _close(lines, section.subtotal):
            flags.append(
                Flag(
                    f"sections[{i}].subtotal",
                    "section_mismatch",
                    f"Section '{section.name}': its lines add up to {money(lines)} but its subtotal says "
                    f"{money(section.subtotal)}.",
                )
            )
    printed = [s.subtotal for s in doc.sections]
    if printed and all(v is not None for v in printed) and doc.subtotal is not None:
        together = sum(printed, Decimal("0"))
        if not _close(together, doc.subtotal):
            flags.append(
                Flag(
                    "subtotal",
                    "sections_total_mismatch",
                    f"The section subtotals add up to {money(together)} but the subtotal says {money(doc.subtotal)}.",
                )
            )
    return flags


def check_lines_sum(doc: ExtractedDocument) -> list[Flag]:
    """The line amounts must add up to the subtotal."""
    lines = _lines_total(doc)
    if lines is None or doc.subtotal is None:
        return []
    if _close(lines, doc.subtotal):
        return []
    return [
        Flag(
            "subtotal",
            "subtotal_mismatch",
            f"Lines add up to {money(lines)} but the subtotal says {money(doc.subtotal)}.",
        )
    ]


def _base(doc: ExtractedDocument) -> Optional[Decimal]:
    return doc.subtotal if doc.subtotal is not None else _lines_total(doc)


def _taxes_added(doc: ExtractedDocument) -> Decimal:
    """All taxes together: added ones count up, withheld ones count down."""
    return _sum(t.amount for t in doc.taxes if not t.withheld) - _sum(t.amount for t in doc.taxes if t.withheld)


def _tax_reason(name: str, rate: Decimal, on: Decimal, inside: bool, per_line: bool, printed: Decimal) -> str:
    pct = f"{rate.normalize():f}%"
    expected = cents(on * rate / (100 + rate) if inside else on * rate / 100)
    if per_line:
        basis = f"{'inside' if inside else 'on'} the lines taxed at that rate ({money(on)} together)"
    else:
        basis = f"inside prices of {money(on)}" if inside else f"of {money(on)}"
    return f"{name} at {pct} {basis} would be {money(expected)} but the document says {money(printed)}."


def check_tax_rates(doc: ExtractedDocument) -> list[Flag]:
    """Where a tax shows its rate: rate x the amount it applies to must give the tax amount.

    Documents differ on what a tax applies to (with or without delivery, for
    example), so several readings are accepted before anything is flagged.

    Where the lines carry their own tax rates, each tax is checked against the
    lines that carry its rate.
    """
    base = _base(doc)
    if base is None:
        return []
    charges = _sum(c.amount for c in doc.charges)
    tolerance = max(Decimal("0.02"), CENT * len(doc.line_items))
    per_line = any(l.tax_rate is not None for l in doc.line_items)
    flags = []
    for i, tax in enumerate(doc.taxes, start=1):
        if tax.rate is None or tax.amount is None:
            continue
        if per_line:
            on = _sum(l.amount for l in doc.line_items if l.tax_rate == tax.rate)
        else:
            on = base - _sum(d.amount for d in doc.discounts)
        bases = (on, on + charges)
        candidates = []
        for amount in bases:
            candidates.append(amount * tax.rate / 100)                    # tax added on top
            candidates.append(amount * tax.rate / (100 + tax.rate))       # tax already inside the prices
        if any(_close(c, tax.amount, tolerance) for c in candidates):
            continue
        reason = _tax_reason(tax.label or "Tax", tax.rate, on, doc.tax_included is True, per_line, tax.amount)
        flags.append(Flag(f"taxes[{i}].amount", "tax_rate_mismatch", reason))
    return flags


def check_total(doc: ExtractedDocument) -> list[Flag]:
    """Subtotal - discounts + charges + taxes (+ rounding) must equal the total.

    Receipts often print prices that already include tax. Then the tax lines
    are information only. Both readings are accepted unless the document says
    which one applies.
    """
    if doc.total is None:
        return []
    base = _base(doc)
    if base is None:
        return []
    before_tax = (base - _sum(d.amount for d in doc.discounts) + _sum(c.amount for c in doc.charges)
                  + (doc.rounding or Decimal("0")))
    tax_added = before_tax + _taxes_added(doc)
    tax_inside = before_tax

    if doc.tax_included is True:
        candidates = [tax_inside]
    elif doc.tax_included is False:
        candidates = [tax_added]
    else:
        candidates = [tax_added, tax_inside]
    if any(_close(c, doc.total) for c in candidates):
        return []
    expected = candidates[0]
    return [
        Flag(
            "total",
            "total_mismatch",
            f"The amounts on the document come to {money(expected)} but the total says "
            f"{money(doc.total)} (off by {money(abs(expected - doc.total))}).",
        )
    ]


def check_balance(doc: ExtractedDocument) -> list[Flag]:
    """Total less what was already paid must equal the balance due."""
    if doc.total is None or doc.amount_paid is None or doc.balance_due is None:
        return []
    expected = doc.total - doc.amount_paid
    if _close(expected, doc.balance_due):
        return []
    return [
        Flag(
            "balance_due",
            "balance_mismatch",
            f"Total {money(doc.total)} less {money(doc.amount_paid)} paid is {money(expected)} "
            f"but the balance due says {money(doc.balance_due)}.",
        )
    ]


def check_not_checked(doc: ExtractedDocument) -> list[Flag]:
    """OK must mean the sums were really checked.

    Two cases are sent to a person instead of being passed:
    - the reader named something on the document that this version does not read;
    - there was nothing to check the total against (no lines and no subtotal).
    """
    flags = [
        Flag("document", "not_checked", f"This version does not check: {item}. Please check this document by hand.")
        for item in doc.outside_this_version
    ]
    if doc.total is not None and _base(doc) is None:
        flags.append(
            Flag("total", "not_checked",
                 "No lines and no subtotal were read, so the total could not be checked. Please check it by hand.")
        )
    return flags


def check_dates(doc: ExtractedDocument, today: Optional[date] = None) -> list[Flag]:
    today = today or date.today()
    flags = []
    if doc.issue_date is not None:
        if doc.issue_date > today:
            flags.append(Flag("issue_date", "date_in_future", f"The date {doc.issue_date.isoformat()} is in the future."))
        elif doc.issue_date.year < 2000:
            flags.append(Flag("issue_date", "date_too_old", f"The date {doc.issue_date.isoformat()} looks wrong (before 2000)."))
    if doc.issue_date is not None and doc.due_date is not None and doc.due_date < doc.issue_date:
        flags.append(
            Flag(
                "due_date",
                "due_before_issue",
                f"The due date {doc.due_date.isoformat()} is before the document date {doc.issue_date.isoformat()}.",
            )
        )
    return flags


# Currency printed as a symbol only. The document does not say which dollar or
# which rupee it means, so the symbol is kept as printed and accepted.
CURRENCY_SYMBOLS = frozenset(
    ["$", "US$", "A$", "AU$", "C$", "CA$", "S$", "NZ$", "HK$", "\u20ac", "\u00a3", "\u00a5", "\u20b9", "RS", "RS.",
     "RM", "R", "KR", "\u20a9", "\u20ab", "\u0e3f", "\u20b1", "\u20aa", "\u20a6", "AED", "DHS"]
)


def check_currency(doc: ExtractedDocument) -> list[Flag]:
    if doc.currency is None:
        return []
    printed = doc.currency.strip().upper()
    if printed in CURRENCIES or printed in CURRENCY_SYMBOLS:
        return []
    return [Flag("currency", "currency_unknown", f"'{doc.currency}' is not a currency we recognise.")]


def _printed_forms(value: Decimal) -> set[str]:
    """The ways an amount can be written on a page: 1240.50, 1,240.50, 1.240,50, 1240,50."""
    plain = f"{abs(value):f}"
    grouped = f"{abs(value):,f}"
    return {plain, grouped, plain.replace(".", ","), grouped.replace(",", "\x00").replace(".", ",").replace("\x00", ".")}


def printed_on_page(value: Decimal, text: str) -> bool:
    """Is this number written anywhere in the text of the page?

    The text stored inside a PDF often comes out with numbers stuck together
    ("44.284.92" for 44.28 and 4.92) or split by odd spaces. So the page text
    is first stripped of all spaces, and the number is looked for inside it.
    This finds every number that really is on the page; its purpose is to
    catch a number that is nowhere on the page at all.
    """
    compact = re.sub(r"[\s'\u00a0]", "", text)
    return any(form in compact for form in _printed_forms(value))


def _amount_fields(doc: ExtractedDocument) -> Iterable[tuple[str, Decimal]]:
    for name in ("subtotal", "rounding", "total", "amount_paid", "balance_due"):
        value = getattr(doc, name)
        if value is not None:
            yield name, value
    for group in ("discounts", "charges", "taxes"):
        for i, item in enumerate(getattr(doc, group), start=1):
            if item.amount is not None:
                yield f"{group}[{i}].amount", item.amount
    for i, section in enumerate(doc.sections, start=1):
        if section.subtotal is not None:
            yield f"sections[{i}].subtotal", section.subtotal
    for i, line in enumerate(doc.line_items, start=1):
        for name in ("quantity", "unit_price", "discount", "amount"):
            value = getattr(line, name)
            if value is not None:
                yield f"line_items[{i}].{name}", value


def check_numbers_printed(doc: ExtractedDocument, text: str) -> list[Flag]:
    """For PDFs that contain their own text: every extracted number must be printed there."""
    flags = []
    for field, value in _amount_fields(doc):
        if value == 0:
            continue
        if not printed_on_page(value, text):
            flags.append(
                Flag(field, "not_printed", f"{money(value)} was read but does not appear in the document's own text.")
            )
    return flags


def review(
    doc: ExtractedDocument,
    text: Optional[str] = None,
    today: Optional[date] = None,
) -> list[Flag]:
    """Run every check. An empty list means the document is OK."""
    profile = PROFILES[doc.doc_type]
    flags = check_required(doc, profile)
    flags += check_line_math(doc)
    flags += check_sections(doc)
    flags += check_lines_sum(doc)
    flags += check_tax_rates(doc)
    flags += check_total(doc)
    flags += check_balance(doc)
    flags += check_not_checked(doc)
    flags += check_dates(doc, today)
    flags += check_currency(doc)
    if text and text.strip():
        flags += check_numbers_printed(doc, text)
    return flags


def status(flags: list[Flag]) -> str:
    return "Check" if flags else "OK"
