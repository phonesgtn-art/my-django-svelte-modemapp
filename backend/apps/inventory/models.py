from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from .validators import normalize_serial, validate_serial


class ImmutableRecordError(Exception):
    """Raised when code tries to change or delete a locked or append-only record."""


class ModemQuerySet(models.QuerySet):
    def available_for_issue(self):
        """Modems that can be issued. Only in-stock modems qualify, so under-repair ones are out."""
        return self.filter(status=Modem.Status.IN_STOCK)


class Modem(models.Model):
    class Status(models.TextChoices):
        IN_STOCK = "in_stock", "In stock"
        ISSUED = "issued", "Issued"
        FAULTY = "faulty", "Faulty"
        UNDER_REPAIR = "under_repair", "Under repair"
        RETIRED = "retired", "Retired"

    serial_number = models.CharField(max_length=64, unique=True, validators=[validate_serial])
    model_name = models.CharField(max_length=100)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.IN_STOCK)
    received_at = models.DateField(default=timezone.localdate)
    unit_cost = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)]
    )
    supplier = models.CharField(max_length=150, blank=True)
    grn_no = models.CharField(max_length=60, blank=True, help_text="Goods receipt note or invoice number.")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ModemQuerySet.as_manager()

    class Meta:
        ordering = ["serial_number"]

    def save(self, *args, **kwargs):
        self.serial_number = normalize_serial(self.serial_number)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.serial_number


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableRecordError("Stock movements cannot be edited.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ImmutableRecordError("Stock movements cannot be edited.")

    def delete(self):
        raise ImmutableRecordError("Stock movements cannot be deleted.")


class StockMovement(models.Model):
    """Append-only log of every receipt, issue, return and status change."""

    class MovementType(models.TextChoices):
        RECEIPT = "receipt", "Receipt"
        ISSUE = "issue", "Issue"
        RETURN = "return", "Return"
        STATUS_CHANGE = "status_change", "Status change"

    modem = models.ForeignKey(Modem, on_delete=models.PROTECT, related_name="movements")
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20, choices=Modem.Status.choices)
    customer = models.ForeignKey(
        "customers.Customer", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    dsl_service = models.ForeignKey(
        "customers.DslService", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    reference = models.CharField(max_length=60, blank=True)
    note = models.TextField(blank=True)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    timestamp = models.DateTimeField(default=timezone.now, db_index=True, editable=False)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ["-timestamp", "-id"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError("Stock movements cannot be edited.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Stock movements cannot be deleted.")

    def __str__(self):
        return f"{self.modem} {self.movement_type} at {self.timestamp:%Y-%m-%d %H:%M}"
