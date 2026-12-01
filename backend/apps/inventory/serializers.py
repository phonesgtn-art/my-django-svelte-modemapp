from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from . import services
from .models import Modem, StockMovement
from .validators import normalize_serial, validate_serial


class ModemSerializer(serializers.ModelSerializer):
    serial_number = serializers.CharField(max_length=64)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    allowed_statuses = serializers.SerializerMethodField()

    class Meta:
        model = Modem
        fields = [
            "id", "serial_number", "model_name", "status", "status_display",
            "allowed_statuses", "received_at", "unit_cost", "supplier", "grn_no", "notes", "created_at",
        ]
        read_only_fields = ["id", "status", "created_at"]

    def get_allowed_statuses(self, modem):
        return sorted(str(s) for s in services.ALLOWED_MANUAL_TRANSITIONS[modem.status])

    def validate_serial_number(self, value):
        value = normalize_serial(value)
        try:
            validate_serial(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages[0])
        existing = Modem.objects.filter(serial_number=value).first()
        if existing:
            raise serializers.ValidationError(
                f"Serial number {value} already exists (status: {existing.get_status_display()})."
            )
        return value


class ChangeStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[(s.value, s.label) for s in Modem.Status if s != Modem.Status.ISSUED]
    )
    note = serializers.CharField(required=False, allow_blank=True, default="")


class MovementSerializer(serializers.ModelSerializer):
    serial_number = serializers.CharField(source="modem.serial_number", read_only=True)
    movement_type_display = serializers.CharField(source="get_movement_type_display", read_only=True)
    customer_name = serializers.SerializerMethodField()
    office_name = serializers.SerializerMethodField()
    phone_numbers = serializers.SerializerMethodField()
    performed_by = serializers.CharField(source="performed_by.username", read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id", "modem", "serial_number", "movement_type", "movement_type_display",
            "from_status", "to_status", "customer_name", "office_name", "phone_numbers",
            "reference", "note", "performed_by", "timestamp",
        ]

    def get_customer_name(self, movement):
        return movement.customer.name if movement.customer_id else None

    def get_office_name(self, movement):
        return movement.customer.office.name if movement.customer_id else None

    def get_phone_numbers(self, movement):
        return movement.dsl_service.phone_list if movement.dsl_service_id else []
