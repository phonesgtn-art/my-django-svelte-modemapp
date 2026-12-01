import os
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


def receipt_path(instance, filename):
    extension = os.path.splitext(filename)[1].lower()
    return f"receipts/{timezone.now():%Y/%m}/issue-{instance.pk}-{uuid.uuid4().hex[:8]}{extension}"


class Issue(models.Model):
    """A modem issued to a customer's DSL line. It stays on record after the modem comes back."""

    class IssueType(models.TextChoices):
        NEW_INSTALLATION = "new_installation", "New installation"
        REPLACEMENT = "replacement", "Replacement"

    class ReturnCondition(models.TextChoices):
        GOOD = "good", "Good"
        FAULTY = "faulty", "Faulty"

    ACCESSORIES = [
        ("power_adapter", "Power Adapter"),
        ("lan_cable", "LAN Cable"),
        ("line_cord", "Line Cord"),
        ("splitter", "Splitter"),
    ]

    modem = models.ForeignKey("inventory.Modem", on_delete=models.PROTECT, related_name="issues")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="issues")
    dsl_service = models.ForeignKey(
        "customers.DslService", on_delete=models.PROTECT, related_name="issues"
    )
    issue_type = models.CharField(max_length=20, choices=IssueType.choices)
    # For a replacement: the issue of the faulty modem that this one replaces.
    replaces = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="replaced_by"
    )
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    issued_at = models.DateTimeField(default=timezone.now, db_index=True)
    accessories = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True)

    returned_at = models.DateTimeField(null=True, blank=True, db_index=True)
    return_condition = models.CharField(max_length=10, choices=ReturnCondition.choices, blank=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    return_notes = models.TextField(blank=True)

    # Customer's signed and stamped receipt for the delivered modem. Blank means pending.
    receipt = models.FileField(upload_to=receipt_path, blank=True)
    receipt_uploaded_at = models.DateTimeField(null=True, blank=True)
    receipt_uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-issued_at", "-id"]

    @property
    def receipt_status(self):
        return "attached" if self.receipt else "pending"

    @property
    def is_active(self):
        return self.returned_at is None

    def __str__(self):
        return f"Issue #{self.pk}: {self.modem} to {self.customer}"
