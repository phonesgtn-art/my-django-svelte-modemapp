from django.db import models

from .validators import normalize_phone, validate_phone


class Office(models.Model):
    class Category(models.TextChoices):
        GOVERNMENT = "government", "Government"
        SEMI_GOVERNMENT = "semi_government", "Semi-government"

    name = models.CharField(max_length=255, unique=True)
    code = models.CharField(max_length=20, blank=True, help_text="Department code printed on advice notes.")
    category = models.CharField(max_length=20, choices=Category.choices)
    address = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Customer(models.Model):
    """A subscriber (section or person) belonging to an office."""

    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="customers")
    name = models.CharField(max_length=255)
    contact_person = models.CharField(max_length=255, blank=True)
    designation = models.CharField(max_length=100, blank=True)
    bps = models.CharField(max_length=10, blank=True, help_text="Basic pay scale of the subscriber.")
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["office__name", "name"]
        constraints = [
            models.UniqueConstraint(fields=["office", "name"], name="uniq_customer_name_per_office"),
        ]

    def __str__(self):
        return f"{self.name} ({self.office})"


class DslService(models.Model):
    class ServiceType(models.TextChoices):
        INTERNET = "internet", "DSL internet"
        INTRANET = "intranet", "Intranet"
        GPON = "gpon", "GPON"
        CIR = "cir", "CIR"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        DISCONNECTED = "disconnected", "Disconnected"

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="dsl_services")
    service_type = models.CharField(
        max_length=10, choices=ServiceType.choices, default=ServiceType.INTERNET
    )
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.ACTIVE)
    bandwidth_mbps = models.PositiveIntegerField(null=True, blank=True)
    package = models.CharField(max_length=50, blank=True)
    msag_location = models.CharField(max_length=100, blank=True)
    slot_port = models.CharField(max_length=50, blank=True)
    file_no = models.CharField(max_length=50, blank=True)
    activation_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"DSL #{self.pk} for {self.customer}"

    @property
    def phone_list(self):
        return [phone.number for phone in self.phone_numbers.all()]


class PhoneNumber(models.Model):
    """A phone number is unique across all DSL services."""

    dsl_service = models.ForeignKey(DslService, on_delete=models.CASCADE, related_name="phone_numbers")
    number = models.CharField(max_length=16, unique=True, validators=[validate_phone])

    class Meta:
        ordering = ["id"]

    def save(self, *args, **kwargs):
        self.number = normalize_phone(self.number)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.number
