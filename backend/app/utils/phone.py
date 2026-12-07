"""Phone number types for request schemas.

Numbers are cleaned before they are checked, so "+91 98220 12345", "098220-12345" and
"9822012345" are all stored as "9822012345". A blank value is stored as None.
"""

import re
from typing import Annotated

from pydantic import BeforeValidator

MOBILE_RE = re.compile(r"^[6-9]\d{9}$")
MOBILE_ERROR = "Mobile number must be a valid 10-digit number starting with 6, 7, 8, or 9"
PHONE_ERROR = "Phone number must be a 10-digit mobile or a landline with its STD code"


def _digits(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    digits = re.sub(r"[\s\-().]", "", text)
    if digits.startswith("+"):
        digits = digits[1:]
    if not digits.isdigit():
        return digits  # let the caller reject it
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0") and digits[1] in "6789":
        digits = digits[1:]
    return digits


def normalise_mobile(value) -> str | None:
    digits = _digits(value)
    if digits is None:
        return None
    if not MOBILE_RE.match(digits):
        raise ValueError(MOBILE_ERROR)
    return digits


def normalise_phone(value) -> str | None:
    """A mobile number, or a landline written with its STD code (e.g. 02162-234567)."""
    digits = _digits(value)
    if digits is None:
        return None
    if MOBILE_RE.match(digits):
        return digits
    if digits.isdigit() and digits.startswith("0") and 10 <= len(digits) <= 12:
        return digits
    raise ValueError(PHONE_ERROR)


def required_mobile(value) -> str:
    digits = normalise_mobile(value)
    if digits is None:
        raise ValueError("Mobile number is required")
    return digits


Mobile = Annotated[str | None, BeforeValidator(normalise_mobile)]
RequiredMobile = Annotated[str, BeforeValidator(required_mobile)]
Phone = Annotated[str | None, BeforeValidator(normalise_phone)]
