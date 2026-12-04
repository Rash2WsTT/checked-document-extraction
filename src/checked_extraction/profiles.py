"""Document profiles.

A profile says, for one type of document, which fields must be present.
Adding a new document type means adding a profile here, its own checks if it
needs any, and its own test set. Nothing else in the tool changes.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    name: str
    required: tuple[str, ...]
    needs_line_items: bool


INVOICE = Profile(
    name="invoice",
    required=("supplier_name", "document_number", "issue_date", "currency", "total"),
    needs_line_items=True,
)

RECEIPT = Profile(
    name="receipt",
    required=("supplier_name", "issue_date", "total"),
    needs_line_items=False,
)

PROFILES = {p.name: p for p in (INVOICE, RECEIPT)}
