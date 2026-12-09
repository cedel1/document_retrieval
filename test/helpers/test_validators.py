"""Tests for shared numeric validation rules and argument conversion."""

from argparse import ArgumentTypeError

import pytest

from src.helpers.validators import (
    is_integer,
    is_non_negative_int,
    is_positive_int,
    validate_non_negative_int,
    validate_positive_int,
)


@pytest.mark.parametrize(
    "value, integer, non_negative, positive",
    [
        (-1, True, False, False),
        (0, True, True, False),
        (2, True, True, True),
        (True, False, False, False),
        (False, False, False, False),
        (2.0, False, False, False),
        ("2", False, False, False),
        (None, False, False, False),
    ],
)
def test_integer_predicates_should_check_values_without_conversion(value, integer, non_negative, positive):
    assert is_integer(value) is integer
    assert is_non_negative_int(value) is non_negative
    assert is_positive_int(value) is positive


@pytest.mark.parametrize("value", [0, 3, "0", "12"])
def test_validate_non_negative_int_should_accept_integer_seconds(value):
    assert validate_non_negative_int(value) == int(value)


@pytest.mark.parametrize("value", [True, False, -1, 1.0, "1.5", "1.0", "abc", None])
def test_validate_non_negative_int_should_reject_non_integer_or_negative_seconds(value):
    with pytest.raises(ArgumentTypeError, match="non-negative integer"):
        validate_non_negative_int(value)


@pytest.mark.parametrize(
    "input_value, expected_value",
    [
        (5, 5),
        (1, 1),
        ("5", 5),
        ("1", 1),
        (None, None),
        (True, 1),
        (2.0, 2),
    ],
)
def test_validate_positive_int_should_return_value_for_valid_input(input_value, expected_value):
    assert validate_positive_int(input_value) == expected_value


@pytest.mark.parametrize("input_value", ["abc", 2.3, -1, -2.1, 0, False, "2.0"])
def test_validate_positive_int_should_raise_for_invalid_input(input_value):
    with pytest.raises(ArgumentTypeError, match="Value must be a positive integer"):
        validate_positive_int(input_value)
