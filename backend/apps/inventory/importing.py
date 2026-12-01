"""CSV import of stock. The import is all-or-nothing."""
import csv
import io
from itertools import islice

from django.db import transaction

from apps.core.exceptions import DomainError

from . import services
from .serializers import ModemSerializer
from .validators import normalize_serial

REQUIRED_COLUMNS = {"serial_number", "model_name"}
MAX_ROWS = 2000
MAX_BYTES = 1_000_000


class ImportRejected(Exception):
    def __init__(self, errors):
        super().__init__("Import rejected.")
        self.errors = errors


def import_modems(upload, user):
    """Create modems from CSV columns serial_number, model_name, received_at, unit_cost,
    supplier, grn_no and notes."""
    if upload.size > MAX_BYTES:
        raise DomainError("The file is larger than 1 MB.", "file")
    try:
        text = upload.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise DomainError("The file must be UTF-8 encoded CSV.", "file")

    reader = csv.DictReader(io.StringIO(text))
    headers = {(h or "").strip() for h in (reader.fieldnames or [])}
    missing = REQUIRED_COLUMNS - headers
    if missing:
        raise DomainError("Missing column(s): " + ", ".join(sorted(missing)) + ".", "file")
    rows = list(islice(reader, MAX_ROWS + 1))
    if len(rows) > MAX_ROWS:
        raise DomainError(f"The file has more than {MAX_ROWS} rows.", "file")

    errors, valid, seen = [], [], set()
    for number, raw in enumerate(rows, start=2):  # Row 1 is the header.
        row = {(k or "").strip(): (v or "").strip() for k, v in raw.items() if isinstance(v, str) or v is None}
        data = {
            "serial_number": row.get("serial_number", ""),
            "model_name": row.get("model_name", ""),
            "notes": row.get("notes", ""),
        }
        if row.get("received_at"):
            data["received_at"] = row["received_at"]
        for column in ("unit_cost", "supplier", "grn_no"):
            if row.get(column):
                data[column] = row[column]
        serializer = ModemSerializer(data=data)
        messages = []
        if not serializer.is_valid():
            for field, field_errors in serializer.errors.items():
                messages += [f"{field}: {message}" for message in field_errors]
        elif serializer.validated_data["serial_number"] in seen:
            messages.append(
                f"serial_number: {serializer.validated_data['serial_number']} appears earlier in this file."
            )
        if messages:
            errors.append({"row": number, "messages": messages})
        else:
            seen.add(normalize_serial(data["serial_number"]))
            valid.append(serializer.validated_data)

    if errors:
        raise ImportRejected(errors)
    with transaction.atomic():
        for item in valid:
            services.receive_modem(**item, user=user)
    return len(valid)
