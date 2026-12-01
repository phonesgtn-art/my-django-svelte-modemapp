from rest_framework import serializers

from apps.customers.models import DslService
from apps.inventory.models import Modem

from .models import Issue


class IssueSerializer(serializers.ModelSerializer):
    serial_number = serializers.CharField(source="modem.serial_number", read_only=True)
    model_name = serializers.CharField(source="modem.model_name", read_only=True)
    issue_type_display = serializers.CharField(source="get_issue_type_display", read_only=True)
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    office_name = serializers.CharField(source="customer.office.name", read_only=True)
    phone_numbers = serializers.ListField(
        child=serializers.CharField(), source="dsl_service.phone_list", read_only=True
    )
    issued_by = serializers.CharField(source="issued_by.username", read_only=True)
    received_by = serializers.SerializerMethodField()
    replaces_serial = serializers.SerializerMethodField()
    is_active = serializers.BooleanField(read_only=True)
    receipt_status = serializers.CharField(read_only=True)
    receipt_uploaded_by = serializers.SerializerMethodField()

    class Meta:
        model = Issue
        fields = [
            "id", "modem", "serial_number", "model_name", "issue_type", "issue_type_display",
            "customer", "customer_name", "office_name", "dsl_service", "phone_numbers",
            "replaces", "replaces_serial", "issued_by", "issued_at", "accessories", "notes",
            "returned_at", "return_condition", "received_by", "return_notes", "is_active",
            "receipt_status", "receipt_uploaded_at", "receipt_uploaded_by",
        ]
        read_only_fields = fields

    def get_received_by(self, issue):
        return issue.received_by.username if issue.received_by_id else None

    def get_receipt_uploaded_by(self, issue):
        return issue.receipt_uploaded_by.username if issue.receipt_uploaded_by_id else None

    def get_replaces_serial(self, issue):
        return issue.replaces.modem.serial_number if issue.replaces_id else None


class IssueCreateSerializer(serializers.Serializer):
    """New installation."""

    modem = serializers.PrimaryKeyRelatedField(queryset=Modem.objects.all())
    dsl_service = serializers.PrimaryKeyRelatedField(queryset=DslService.objects.all())
    accessories = serializers.ListField(
        child=serializers.ChoiceField(choices=Issue.ACCESSORIES), required=False, default=list
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class ReplaceSerializer(serializers.Serializer):
    issue = serializers.PrimaryKeyRelatedField(
        queryset=Issue.objects.all(), help_text="The active issue holding the faulty modem."
    )
    replacement_modem = serializers.PrimaryKeyRelatedField(queryset=Modem.objects.all())
    accessories = serializers.ListField(
        child=serializers.ChoiceField(choices=Issue.ACCESSORIES), required=False, default=list
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class ReturnSerializer(serializers.Serializer):
    condition = serializers.ChoiceField(choices=Issue.ReturnCondition.choices)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
