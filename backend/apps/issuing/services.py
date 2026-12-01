"""Issuing, replacement and return workflows. Each runs in one transaction."""
import os

from django.db import transaction
from django.utils import timezone

from apps.core.exceptions import DomainError
from apps.customers.models import DslService
from apps.inventory.models import Modem, StockMovement
from apps.inventory.services import lock_modem, record_status_change

from .models import Issue

Status = Modem.Status
MovementType = StockMovement.MovementType


def _require_issuable(modem, field="modem"):
    if modem.status != Status.IN_STOCK:
        raise DomainError(
            f"Modem {modem.serial_number} cannot be issued because it is "
            f"'{modem.get_status_display()}'. Only modems in stock can be issued.",
            field,
        )


@transaction.atomic
def issue_new_modem(*, modem, dsl_service, user, notes="", accessories=()):
    """New installation on a line that has no modem."""
    modem = lock_modem(modem.pk)
    _require_issuable(modem)
    service = DslService.objects.select_for_update().select_related("customer").get(pk=dsl_service.pk)
    if service.status != DslService.Status.ACTIVE:
        raise DomainError("This DSL service is disconnected.", "dsl_service")
    current = Issue.objects.filter(dsl_service=service, returned_at__isnull=True).select_related("modem").first()
    if current:
        raise DomainError(
            f"This DSL service already has modem {current.modem.serial_number}. "
            "Record a replacement instead.",
            "dsl_service",
        )
    issue = Issue.objects.create(
        modem=modem,
        customer=service.customer,
        dsl_service=service,
        issue_type=Issue.IssueType.NEW_INSTALLATION,
        issued_by=user,
        accessories=list(accessories),
        notes=notes,
    )
    record_status_change(
        modem, Status.ISSUED, MovementType.ISSUE, user,
        customer=service.customer, dsl_service=service, reference=f"Issue #{issue.pk}", note=notes,
    )
    return issue


@transaction.atomic
def replace_faulty_modem(*, issue, replacement_modem, user, notes="", accessories=()):
    """Return the faulty modem of an active issue and issue a replacement on the same line."""
    issue = Issue.objects.select_for_update().get(pk=issue.pk)
    if issue.returned_at is not None:
        raise DomainError("This modem was already returned. Pick the modem now installed.", "issue")
    if replacement_modem.pk == issue.modem_id:
        raise DomainError("The replacement must be a different modem from the faulty one.", "replacement_modem")

    locked = {
        m.pk: m
        for m in Modem.objects.select_for_update()
        .filter(pk__in=[issue.modem_id, replacement_modem.pk])
        .order_by("pk")
    }
    faulty, replacement = locked[issue.modem_id], locked[replacement_modem.pk]
    _require_issuable(replacement, "replacement_modem")

    issue.returned_at = timezone.now()
    issue.return_condition = Issue.ReturnCondition.FAULTY
    issue.received_by = user
    issue.return_notes = notes
    issue.save(update_fields=["returned_at", "return_condition", "received_by", "return_notes"])
    record_status_change(
        faulty, Status.FAULTY, MovementType.RETURN, user,
        customer=issue.customer, dsl_service=issue.dsl_service,
        reference=f"Issue #{issue.pk}", note=notes or "Returned faulty",
    )

    new_issue = Issue.objects.create(
        modem=replacement,
        customer=issue.customer,
        dsl_service=issue.dsl_service,
        issue_type=Issue.IssueType.REPLACEMENT,
        replaces=issue,
        issued_by=user,
        accessories=list(accessories),
        notes=notes,
    )
    record_status_change(
        replacement, Status.ISSUED, MovementType.ISSUE, user,
        customer=issue.customer, dsl_service=issue.dsl_service,
        reference=f"Issue #{new_issue.pk} (replaces issue #{issue.pk})", note=notes,
    )
    return new_issue


@transaction.atomic
def return_modem(*, issue, condition, user, notes=""):
    """Take a modem back without a replacement, for example when a line is disconnected."""
    issue = Issue.objects.select_for_update().get(pk=issue.pk)
    if issue.returned_at is not None:
        raise DomainError("This modem was already returned.", "issue")
    modem = lock_modem(issue.modem_id)
    issue.returned_at = timezone.now()
    issue.return_condition = condition
    issue.received_by = user
    issue.return_notes = notes
    issue.save(update_fields=["returned_at", "return_condition", "received_by", "return_notes"])
    to_status = Status.IN_STOCK if condition == Issue.ReturnCondition.GOOD else Status.FAULTY
    record_status_change(
        modem, to_status, MovementType.RETURN, user,
        customer=issue.customer, dsl_service=issue.dsl_service,
        reference=f"Issue #{issue.pk}", note=notes,
    )
    return issue


RECEIPT_SIGNATURES = {
    ".pdf": (b"%PDF",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".png": (b"\x89PNG",),
}
RECEIPT_MAX_BYTES = 5 * 1024 * 1024


@transaction.atomic
def attach_receipt(*, issue, upload, user, allow_replace=False):
    """Attach the customer's signed and stamped receipt (PDF, JPG or PNG, up to 5 MB)."""
    extension = os.path.splitext(upload.name)[1].lower()
    if extension not in RECEIPT_SIGNATURES:
        raise DomainError("The receipt must be a PDF, JPG or PNG file.", "receipt")
    if upload.size > RECEIPT_MAX_BYTES:
        raise DomainError("The receipt must be 5 MB or smaller.", "receipt")
    head = upload.read(8)
    upload.seek(0)
    if not head.startswith(RECEIPT_SIGNATURES[extension]):
        raise DomainError("The file content does not match its type. Scan or save it again.", "receipt")

    issue = Issue.objects.select_for_update().get(pk=issue.pk)
    if issue.receipt and not allow_replace:
        raise DomainError(
            "A receipt is already attached. Only an administrator can replace it.", "receipt"
        )
    old_name = issue.receipt.name if issue.receipt else None
    issue.receipt.save(upload.name, upload, save=False)
    issue.receipt_uploaded_at = timezone.now()
    issue.receipt_uploaded_by = user
    issue.save(update_fields=["receipt", "receipt_uploaded_at", "receipt_uploaded_by"])
    if old_name:
        issue.receipt.storage.delete(old_name)
    return issue
