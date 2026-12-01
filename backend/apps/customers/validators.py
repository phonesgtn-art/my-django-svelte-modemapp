import re

from django.core.exceptions import ValidationError

_PHONE_PATTERN = re.compile(r"^\+?\d{6,15}$")
_SEPARATORS = re.compile(r"[\s\-().]")


def normalize_phone(value):
    """Remove spaces, dashes, dots and brackets so equal numbers compare equal."""
    return _SEPARATORS.sub("", str(value))


def validate_phone(value):
    if not _PHONE_PATTERN.match(value):
        raise ValidationError(
            "Enter a valid phone number: 6 to 15 digits with an optional leading +.",
            code="invalid_phone",
        )
