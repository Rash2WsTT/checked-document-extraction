"""A stand-in for the AI model, used only by the tests.

It answers the way a perfect copyist would: every value as text, exactly as
the sample maker printed it. The tests can also tell it to make a mistake or
to fail, to see what the tool does then.
"""

import json

from checked_extraction.reader import GeminiReader
from checked_extraction.schema import ExtractedDocument


def money(value):
    return None if value is None else f"{value:,.2f}"


def as_printed_answer(doc: ExtractedDocument) -> dict:
    return {
        "doc_type": doc.doc_type, "is_credit_note": doc.is_credit_note,
        "supplier_name": doc.supplier_name, "document_number": doc.document_number,
        "issue_date": doc.issue_date.isoformat() if doc.issue_date else None,
        "due_date": doc.due_date.isoformat() if doc.due_date else None,
        "payment_terms": doc.payment_terms, "currency": doc.currency,
        "line_items": [{"section": l.section, "description": l.description, "quantity": f"{l.quantity:f}",
                        "unit_price": money(l.unit_price), "discount": money(l.discount),
                        "tax_rate": None if l.tax_rate is None else f"{l.tax_rate.normalize():f}%",
                        "amount": money(l.amount)} for l in doc.line_items],
        "sections": [{"name": s.name, "subtotal": money(s.subtotal)} for s in doc.sections],
        "subtotal": money(doc.subtotal),
        "discounts": [{"label": d.label, "amount": money(d.amount)} for d in doc.discounts],
        "charges": [{"label": c.label, "amount": money(c.amount)} for c in doc.charges],
        "taxes": [{"label": t.label, "rate": None if t.rate is None else f"{t.rate.normalize():f}%",
                   "amount": money(t.amount), "withheld": t.withheld} for t in doc.taxes],
        "rounding": money(doc.rounding), "total": money(doc.total), "tax_included": doc.tax_included,
        "amount_paid": money(doc.amount_paid), "balance_due": money(doc.balance_due),
        "outside_this_version": list(doc.outside_this_version),
    }


class Busy(Exception):
    status_code = 429


class Overloaded(Exception):
    """What Google answered on 10 Dec 2026: 503, "the model is currently experiencing high demand"."""
    status_code = 503


class FakeReader(GeminiReader):
    """Answers from a list of known documents instead of calling Google."""

    def __init__(self, samples, change=None, fail=None):
        self.slept = []
        self.now = 0.0
        super().__init__(api_key="not-a-real-key", sleep=self._sleep_fake, clock=lambda: self.now)
        self.by_size = {}
        self.samples, self.change, self.fail = samples, change, list(fail or [])
        self.current = None

    def _sleep_fake(self, seconds):
        self.slept.append(seconds)
        self.now += seconds

    def read(self, path):
        self.current = path.name if hasattr(path, "name") else str(path)
        return super().read(path)

    def ask(self, data, kind, mime_type):
        if self.fail:
            error = self.fail.pop(0)
            if error is not None:
                raise error
        answer = as_printed_answer(self.samples[self.current])
        if self.change:
            self.change(self.current, answer)
        return json.dumps(answer)
