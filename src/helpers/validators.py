"""Reusable value predicates and numeric argument validators."""

import argparse
from pathlib import Path
from typing import Any, TypeGuard, overload


def is_integer(value: Any) -> TypeGuard[int]:
    """Check for an integer value, excluding booleans."""
    return isinstance(value, int) and not isinstance(value, bool)


def is_non_negative_int(value: Any) -> TypeGuard[int]:
    """Check for an integer value greater than or equal to zero."""
    return is_integer(value) and value >= 0


def is_positive_int(value: Any) -> TypeGuard[int]:
    """Check for an integer value greater than zero."""
    return is_non_negative_int(value) and value > 0


def is_non_empty_string(value: Any) -> TypeGuard[str]:
    """Check for a string containing at least one non-whitespace character."""
    return isinstance(value, str) and bool(value.strip())


def is_single_folder_name(value: Any) -> TypeGuard[str]:
    """Check for a non-empty folder name rather than a path."""
    return (
        is_non_empty_string(value)
        and value not in (".", "..")
        and not any(separator in value for separator in ("/", "\\"))
        and Path(value).name == value
    )


def is_string_list(value: Any) -> TypeGuard[list[str]]:
    """Check for a list of strings, allowing empty lists and empty strings."""
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def validate_non_negative_int(value: Any) -> int:
    """Validate and convert an integer or integer string for argparse."""
    if is_integer(value) or isinstance(value, str):
        try:
            result = int(value)
            if is_non_negative_int(result):
                return result
        except ValueError:
            pass
    raise argparse.ArgumentTypeError("Value must be a non-negative integer")


@overload
def validate_positive_int(value: int) -> int: ...


@overload
def validate_positive_int(value: Any) -> int | None: ...


def validate_positive_int(value: Any) -> int | None:
    """Validate and convert a positive integer for argparse.

    Preserve None passthrough and acceptance of True and integral floats.
    """
    if value is None:
        return None
    try:
        int_value = int(value)
        if is_positive_int(int_value) and int_value == float(value):
            return int_value
    except (ValueError, TypeError):
        pass

    raise argparse.ArgumentTypeError("Value must be a positive integer")
