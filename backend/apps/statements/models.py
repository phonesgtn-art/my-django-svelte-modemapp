from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.inventory.models import ImmutableRecordError


class StockStatement(models.Model):
    """A monthly or yearly stock statement. Once approved it is locked."""

    class PeriodType(models.TextChoices):
        MONTH = "month", "Monthly"
        YEAR = "year", "Yearly"

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"

    period_type = models.CharField(max_length=10, choices=PeriodType.choices)
    period_start = models.DateField()
    period_end = models.DateField()
    label = models.CharField(max_length=40)
    state = models.CharField(max_length=10, choices=State.choices, default=State.DRAFT)
    data = models.JSONField(default=dict)
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    prepared_at = models.DateTimeField(default=timezone.now)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-period_start", "period_type"]
        constraints = [
            models.UniqueConstraint(fields=["period_type", "period_start"], name="uniq_statement_period"),
        ]

    def _is_locked(self):
        return bool(self.pk) and StockStatement.objects.filter(pk=self.pk, state=self.State.APPROVED).exists()

    def save(self, *args, **kwargs):
        if self._is_locked():
            raise ImmutableRecordError("An approved statement cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self._is_locked():
            raise ImmutableRecordError("An approved statement cannot be deleted.")
        super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.get_period_type_display()} statement {self.label}"
