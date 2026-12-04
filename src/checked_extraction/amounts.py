"""Turning printed text into exact numbers and dates.

The AI model copies amounts as text, exactly as printed ("1,234.50", "(84.00)",
"12.5%"). Turning that text into a number is done here, in code, so the
printed decimals are never lost and the model never does arithmetic.

Version one reads English-language documents: a dot is the decimal point and a
comma separates thousands. The continental style (1.234,50) is recognised when
both marks are present, or when a comma is followed by one or two digits.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Optional

_MINUS = str.maketrans({"−": "-", "–": "-", "—": "-"})   # printed minus signs and dashes


def parse_amount(text: Optional[str]) -> Optional[Decimal]:
    """'1,234.50' -> 1234.50; '(84.00)' -> -84.00; '84.00-' -> -84.00; '$ 12.5' -> 12.5.

    Returns None for nothing printed. Raises ValueError when the text is not a number.
    """
    if text is None:
        return None
    raw = str(text).strip().translate(_MINUS)
    if not raw or raw.lower() in ("null", "none", "n/a", "-"):
        return None
    digits = [i for i, ch in enumerate(raw) if ch.isdigit()]
    if not digits:
        raise ValueError(f"not a number: {text!r}")
    before, core, after = raw[:digits[0]], raw[digits[0]:digits[-1] + 1], raw[digits[-1] + 1:]
    negative = "-" in before or "-" in after or ("(" in before and ")" in after) or "CR" in after.upper()
    body = re.sub(r"[ '\u00a0]", "", core)                # 1 234.50 and 1'234.50
    if re.search(r"[^0-9.,]", body):
        raise ValueError(f"not a number: {text!r}")
    if "," in body and "." in body:
        if body.rfind(",") > body.rfind("."):            # 1.234,50
            body = body.replace(".", "").replace(",", ".")
        else:                                            # 1,234.50
            body = body.replace(",", "")
    elif "," in body:
        head, _, tail = body.rpartition(",")
        if len(tail) == 3 and head:                      # 1,234 or 12,345,678: thousands
            body = body.replace(",", "")
        else:                                            # 12,5: decimal comma
            body = head.replace(",", "") + "." + tail
    try:
        value = Decimal(body)
    except InvalidOperation as error:
        raise ValueError(f"not a number: {text!r}") from error
    return -value if negative else value


def parse_rate(text: Optional[str]) -> Optional[Decimal]:
    """'10%' -> 10; '7.5 %' -> 7.5."""
    if text is None:
        return None
    return parse_amount(str(text).replace("%", ""))


def parse_date(text: Optional[str]) -> Optional[date]:
    """The model is asked for YYYY-MM-DD. Anything else raises ValueError."""
    if text is None or not str(text).strip() or str(text).strip().lower() in ("null", "none"):
        return None
    return date.fromisoformat(str(text).strip()[:10])
