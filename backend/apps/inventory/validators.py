import re

from django.core.exceptions import ValidationError

_SERIAL_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._/-]{3,63}$", re.IGNORECASE)


def normalize_serial(value):
    return str(value).strip().upper()


def validate_serial(value):
    if not _SERIAL_PATTERN.match(value):
        raise ValidationError(
            "Serial number must be 4 to 64 characters: letters, digits and . _ / - only, "
            "starting with a letter or digit.",
            code="invalid_serial",
        )
