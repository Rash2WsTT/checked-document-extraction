"""The field list: what is read from every invoice or receipt.

The AI model fills this structure, copying what is printed. Amounts are kept
as exact decimals, never as floating-point numbers, so that 0.1 + 0.2 is
exactly 0.3.

Real documents vary, so the structure allows for:
- lines grouped under headings (sections), each with its own subtotal
- more than one tax (for example GST and PST), each with its own label and rate
- a tax that is taken off instead of added (withholding tax)
- discounts on a line and discounts on the whole document
- extra charges (delivery, service charge, tip)
- money already paid and the balance still due
- different tax rates on different lines
- credit notes, where the amounts are negative
- anything this version does not read: it is named, so the document is never passed as OK
- values the reader could not make out with certainty: they are named, and the document goes to a person
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    """One line of the document: what was sold, how many, at what price."""

    section: Optional[str] = Field(default=None, description="Heading this line sits under, if lines are grouped")
    description: Optional[str] = None
    quantity: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None
    discount: Optional[Decimal] = Field(default=None, description="Discount on this line, as a positive amount")
    tax_rate: Optional[Decimal] = Field(default=None, description="Tax rate printed on this line, in percent")
    amount: Optional[Decimal] = None


class Section(BaseModel):
    """A group of lines under one heading, with the subtotal printed for it."""

    name: str
    subtotal: Optional[Decimal] = None


class Tax(BaseModel):
    """One tax line, as printed: its name, its rate if shown, its amount."""

    label: Optional[str] = Field(default=None, description="Name as printed, for example GST, VAT, PST, Sales tax")
    rate: Optional[Decimal] = Field(default=None, description="Rate in percent, if printed")
    amount: Optional[Decimal] = None
    withheld: bool = Field(default=False, description="True for a tax that is taken off the total (withholding)")


class Adjustment(BaseModel):
    """A discount or an extra charge on the whole document, as a positive amount."""

    label: Optional[str] = None
    amount: Optional[Decimal] = None


class ExtractedDocument(BaseModel):
    """Everything read from one invoice or receipt, copied as printed."""

    doc_type: Literal["invoice", "receipt"] = "invoice"
    is_credit_note: bool = Field(default=False, description="True for a credit note (money given back; amounts are negative)")
    supplier_name: Optional[str] = None
    document_number: Optional[str] = None
    issue_date: Optional[date] = None
    due_date: Optional[date] = None
    payment_terms: Optional[str] = Field(default=None, description="Payment terms as printed, for example Net 30")
    currency: Optional[str] = Field(default=None, description="Three-letter code, for example USD")
    line_items: list[LineItem] = Field(default_factory=list)
    sections: list[Section] = Field(default_factory=list)
    subtotal: Optional[Decimal] = Field(default=None, description="Sum of the lines, before discounts, charges and tax")
    discounts: list[Adjustment] = Field(default_factory=list)
    charges: list[Adjustment] = Field(default_factory=list, description="Delivery, service charge, tip and similar")
    taxes: list[Tax] = Field(default_factory=list)
    rounding: Optional[Decimal] = Field(default=None, description="Rounding adjustment printed on the document, if any")
    total: Optional[Decimal] = Field(default=None, description="Final amount of the document")
    tax_included: Optional[bool] = Field(default=None, description="True when the printed prices already include tax")
    amount_paid: Optional[Decimal] = Field(default=None, description="Deposit or payment already received, if printed")
    balance_due: Optional[Decimal] = Field(default=None, description="What is still to pay, if printed")
    outside_this_version: list[str] = Field(
        default_factory=list,
        description="Things seen on the document that this version does not read or check, in plain words "
                    "(for example: a second currency, handwritten changes, a tax charged on another tax)",
    )
    unclear: list[str] = Field(
        default_factory=list,
        description="Names of the fields whose printed value the reader said it could not make out with certainty",
    )
