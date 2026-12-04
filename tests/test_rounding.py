from decimal import Decimal as D

import pytest

from checked_extraction.rounding import as_printed, cents, decimals_of, shown


def test_two_decimals_or_fewer_are_left_alone():
    for text in ("419.10", "419.1", "419", "0.05", "-84.00"):
        assert shown(D(text)) == D(text) and str(shown(D(text))) == text


def test_more_than_two_decimals_goes_to_two_with_a_half_going_up():
    assert shown(D("2.345")) == D("2.35")
    assert shown(D("2.344")) == D("2.34")
    assert shown(D("0.125")) == D("0.13")
    assert shown(D("-2.345")) == D("-2.35")
    assert shown(D("13.7450")) == D("13.75")


def test_whole_numbers_on_request():
    assert shown(D("441.72"), decimals=0) == D("442")
    assert shown(D("441.50"), decimals=0) == D("442")
    assert shown(D("441.49"), decimals=0) == D("441")
    assert shown(D("-2.5"), decimals=0) == D("-3")
    assert shown(D("381"), decimals=0) == D("381")
    with pytest.raises(ValueError):
        shown(D("1.5"), decimals=1)


def test_printed_form_keeps_every_decimal():
    assert as_printed(D("1240")) == "1,240.00"
    assert as_printed(D("1240.5")) == "1,240.50"
    assert as_printed(D("0.0125")) == "0.0125"
    assert decimals_of(D("12.50")) == 2 and decimals_of(D("0.0125")) == 4 and decimals_of(D("7")) == 0


def test_calculated_amounts_round_a_half_up():
    assert cents(D("0.025")) == D("0.03")
    assert cents(D("0.375")) == D("0.38")
