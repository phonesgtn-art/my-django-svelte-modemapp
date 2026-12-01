from rest_framework import serializers

from .models import StockStatement


class StatementSerializer(serializers.ModelSerializer):
    period_type_display = serializers.CharField(source="get_period_type_display", read_only=True)
    state_display = serializers.CharField(source="get_state_display", read_only=True)
    prepared_by = serializers.CharField(source="prepared_by.username", read_only=True)
    approved_by = serializers.SerializerMethodField()
    summary = serializers.SerializerMethodField()

    class Meta:
        model = StockStatement
        fields = [
            "id", "period_type", "period_type_display", "label", "period_start", "period_end",
            "state", "state_display", "prepared_by", "prepared_at", "approved_by", "approved_at", "summary",
        ]
        read_only_fields = fields

    def get_approved_by(self, statement):
        return statement.approved_by.username if statement.approved_by_id else None

    def get_summary(self, statement):
        return statement.data.get("summary", {})


class StatementDetailSerializer(StatementSerializer):
    class Meta(StatementSerializer.Meta):
        fields = StatementSerializer.Meta.fields + ["data"]
        read_only_fields = fields


class GenerateSerializer(serializers.Serializer):
    """`year` is the calendar year for a month, or the year the fiscal year starts in."""

    period_type = serializers.ChoiceField(choices=StockStatement.PeriodType.choices)
    year = serializers.IntegerField(min_value=2000, max_value=2100)
    month = serializers.IntegerField(min_value=1, max_value=12, required=False)

    def validate(self, attrs):
        if attrs["period_type"] == "month" and "month" not in attrs:
            raise serializers.ValidationError({"month": "Choose the month."})
        return attrs


class SetCostSerializer(serializers.Serializer):
    model_name = serializers.CharField()
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
