from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers
from rest_framework.validators import UniqueTogetherValidator, UniqueValidator

from .models import Customer, DslService, Office, PhoneNumber
from .validators import normalize_phone, validate_phone


class OfficeSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Office
        fields = ["id", "name", "code", "category", "category_display", "address"]
        extra_kwargs = {
            "name": {
                "validators": [
                    UniqueValidator(
                        queryset=Office.objects.all(),
                        message="An office with this name already exists.",
                    )
                ]
            }
        }


class CustomerSerializer(serializers.ModelSerializer):
    office_name = serializers.CharField(source="office.name", read_only=True)

    class Meta:
        model = Customer
        fields = [
            "id", "office", "office_name", "name", "contact_person", "designation", "bps",
            "address", "is_active",
        ]
        validators = [
            UniqueTogetherValidator(
                queryset=Customer.objects.all(),
                fields=["office", "name"],
                message="This office already has a customer with this name.",
            )
        ]


class DslServiceSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    office_name = serializers.CharField(source="customer.office.name", read_only=True)
    service_type_display = serializers.CharField(source="get_service_type_display", read_only=True)
    phone_numbers = serializers.ListField(
        child=serializers.CharField(max_length=32), source="phone_list", required=False
    )
    active_issue = serializers.SerializerMethodField()

    class Meta:
        model = DslService
        fields = [
            "id", "customer", "customer_name", "office_name", "service_type", "service_type_display",
            "status", "bandwidth_mbps", "package", "msag_location", "slot_port", "file_no",
            "activation_date", "notes", "phone_numbers", "active_issue", "created_at",
        ]
        read_only_fields = ["created_at"]

    def get_active_issue(self, service):
        """The issue holding the modem now installed on this line, if any."""
        issues = getattr(service, "active_issues", None)
        if issues is None:
            issues = list(service.issues.filter(returned_at__isnull=True).select_related("modem"))
        if not issues:
            return None
        return {"id": issues[0].pk, "serial_number": issues[0].modem.serial_number}

    def validate_phone_numbers(self, values):
        numbers = []
        for raw in values:
            number = normalize_phone(raw)
            try:
                validate_phone(number)
            except DjangoValidationError as exc:
                raise serializers.ValidationError(f"'{raw}': {exc.messages[0]}")
            if number in numbers:
                raise serializers.ValidationError(f"Phone number {number} is listed more than once.")
            numbers.append(number)
        clashes = PhoneNumber.objects.filter(number__in=numbers).select_related(
            "dsl_service__customer__office"
        )
        if self.instance is not None:
            clashes = clashes.exclude(dsl_service=self.instance)
        messages = [
            f"Phone number {p.number} is already assigned to DSL service #{p.dsl_service_id} "
            f"({p.dsl_service.customer.name}, {p.dsl_service.customer.office.name})."
            for p in clashes
        ]
        if messages:
            raise serializers.ValidationError(messages)
        return numbers

    def _save_numbers(self, service, numbers):
        service.phone_numbers.exclude(number__in=numbers).delete()
        existing = set(service.phone_numbers.values_list("number", flat=True))
        for number in numbers:
            if number not in existing:
                PhoneNumber.objects.create(dsl_service=service, number=number)

    def create(self, validated_data):
        numbers = validated_data.pop("phone_list", [])
        try:
            with transaction.atomic():
                service = DslService.objects.create(**validated_data)
                self._save_numbers(service, numbers)
        except IntegrityError:
            raise serializers.ValidationError(
                {"phone_numbers": ["A phone number was just assigned to another DSL service."]}
            )
        return service

    def update(self, instance, validated_data):
        numbers = validated_data.pop("phone_list", None)
        try:
            with transaction.atomic():
                instance = super().update(instance, validated_data)
                if numbers is not None:
                    self._save_numbers(instance, numbers)
        except IntegrityError:
            raise serializers.ValidationError(
                {"phone_numbers": ["A phone number was just assigned to another DSL service."]}
            )
        return instance
