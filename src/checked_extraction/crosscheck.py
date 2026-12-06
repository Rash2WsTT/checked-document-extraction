"""Two readers, compared field by field.

A scan or a photo has no text stored inside, so the tool cannot check a number
against the page. Worse, when a picture is too poor to read, a model may fill
in values that look right and add up. So every picture is read by two
different models. Where they give different values, at least one is wrong:
that field is flagged. The share of fields on which they agree is the
"reading agreement" of the document. Below the line (90%), the picture is
turned away: its values are not given as results and a better scan is needed.

Only fields that at least one reader filled in are counted, so a document
with many empty fields does not look better read than it was.

What this cannot catch: a value both readers misread in the same way.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from .checks import Flag
from .compare import HEADER_FIELDS, LIST_FIELDS, _same
from .schema import ExtractedDocument

AGREEMENT_LINE = Decimal("0.90")      # fixed in version one; run() takes it as a setting for later

HEADER_WORDS = {
    "doc_type": "the type of document", "is_credit_note": "whether this is a credit note",
    "supplier_name": "the supplier", "document_number": "the invoice / receipt number",
    "issue_date": "the document date", "due_date": "the due date", "payment_terms": "the payment terms",
    "currency": "the currency",
    "subtotal": "the subtotal", "rounding": "the rounding", "total": "the total",
    "tax_included": "whether the prices include tax", "amount_paid": "the amount already paid",
    "balance_due": "the balance due",
}
GROUP_WORDS = {"line_items": "line", "sections": "section", "discounts": "discount", "charges": "charge", "taxes": "tax"}
GROUP_PLURAL = {"line_items": "lines", "sections": "sections", "discounts": "discounts", "charges": "charges", "taxes": "taxes"}
FIELD_WORDS = {
    "section": "section", "description": "description", "quantity": "quantity", "unit_price": "unit price",
    "discount": "line discount", "tax_rate": "tax rate", "amount": "amount", "name": "name",
    "subtotal": "subtotal", "label": "name", "rate": "rate", "withheld": "withheld or not",
}
ALWAYS_COUNTED = {"doc_type", "is_credit_note", "withheld"}    # these always hold a value


@dataclass
class CrossCheck:
    agreement: Optional[Decimal]          # share of counted fields with the same value; None if nothing was filled in
    same: int = 0
    counted: int = 0
    flags: list[Flag] = field(default_factory=list)

    @property
    def percent(self) -> Optional[int]:
        """Whole percent, rounded down, so 89.9% never shows as 90."""
        return None if self.agreement is None else int(self.agreement * 100)


def _empty(value) -> bool:
    return value is None or value == ""


def _show(value) -> str:
    return "nothing" if _empty(value) else str(value)


def cross_check(first: ExtractedDocument, second: ExtractedDocument) -> CrossCheck:
    """Compare two readings of the same document. The flags name every field on which they differ."""
    same = counted = 0
    flags: list[Flag] = []

    def look(name: str, where: str, words: str, a, b):
        nonlocal same, counted
        if name not in ALWAYS_COUNTED and _empty(a) and _empty(b):
            return
        counted += 1
        if _same(a, b):
            same += 1
        else:
            flags.append(Flag(where, "readers_differ", f"Two readers disagree on {words}: {_show(a)} or {_show(b)}."))

    for name in HEADER_FIELDS:
        look(name, name, HEADER_WORDS[name], getattr(first, name), getattr(second, name))
    for group, names in LIST_FIELDS.items():
        a_items, b_items = getattr(first, group), getattr(second, group)
        if a_items or b_items:
            counted += 1
            if len(a_items) == len(b_items):
                same += 1
            else:
                flags.append(Flag(group, "readers_differ",
                                  f"Two readers disagree on how many {GROUP_PLURAL[group]} there are: "
                                  f"{len(a_items)} or {len(b_items)}."))
        for i, (a, b) in enumerate(zip(a_items, b_items), start=1):
            for name in names:
                look(name, f"{group}[{i}].{name}", f"{GROUP_WORDS[group]} {i} {FIELD_WORDS[name]}",
                     getattr(a, name), getattr(b, name))
        for extra in a_items[len(b_items):] or b_items[len(a_items):]:       # what only one reader saw counts against
            counted += sum(1 for name in names if not _empty(getattr(extra, name)))
    agreement = Decimal(same) / Decimal(counted) if counted else None
    return CrossCheck(agreement, same, counted, flags)


def turned_away_reason(check: CrossCheck, line: Decimal = AGREEMENT_LINE) -> str:
    if check.agreement is None:
        return "Neither reader could read anything on this picture. A better scan or photo is needed."
    return (f"Two readers agree on only {check.percent}% of the fields they filled in (the line is {int(line * 100)}%). "
            "The picture is too poor to rely on: a better scan or photo is needed.")
