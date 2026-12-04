from datetime import date
from decimal import Decimal as D

import pytest

from checked_extraction.amounts import parse_amount, parse_date, parse_rate


@pytest.mark.parametrize("text, value", [
    ("1,234.50", "1234.50"), ("1234.5", "1234.5"), ("0.0125", "0.0125"), ("12", "12"),
    ("$ 1,240.00", "1240.00"), ("USD 98.50", "98.50"), ("Rs. 12,450.00", "12450.00"),
    ("-84.00", "-84.00"), ("(84.00)", "-84.00"), ("84.00-", "-84.00"), ("−84.00", "-84.00"), ("84.00 CR", "-84.00"),
    ("1 234.50", "1234.50"), ("CHF 1'200.00", "1200.00"), ("Total: 45.00 USD", "45.00"),
    ("1.234,50", "1234.50"), ("12,5", "12.5"), ("1,234", "1234"), ("12,345,678.90", "12345678.90"),
])
def test_amounts_are_read_exactly_as_printed(text, value):
    result = parse_amount(text)
    assert result == D(value) and str(result) == value          # the same decimals as printed


def test_nothing_printed_is_nothing():
    for text in (None, "", "  ", "null", "N/A", "-"):
        assert parse_amount(text) is None


def test_text_that_is_not_a_number_is_refused_not_guessed():
    for text in ("see attached", "TBC", "1.2.3.4x", "12-50", "3 x 4.75"):
        with pytest.raises(ValueError):
            parse_amount(text)


def test_rates_and_dates():
    assert parse_rate("10%") == D("10") and parse_rate("7.5 %") == D("7.5") and parse_rate(None) is None
    assert parse_date("2026-11-02") == date(2026, 11, 2) and parse_date(None) is None and parse_date("") is None
    with pytest.raises(ValueError):
        parse_date("02/11/2026")
