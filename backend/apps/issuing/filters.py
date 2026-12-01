from django_filters import rest_framework as filters

from apps.core.dates import start_of_day, start_of_next_day
from apps.customers.validators import normalize_phone

from .models import Issue


class IssueFilter(filters.FilterSet):
    serial = filters.CharFilter(field_name="modem__serial_number", lookup_expr="icontains")
    issue_type = filters.ChoiceFilter(choices=Issue.IssueType.choices)
    state = filters.ChoiceFilter(
        choices=[("active", "Active"), ("returned", "Returned")], method="filter_state"
    )
    receipt = filters.ChoiceFilter(
        choices=[("pending", "Pending"), ("attached", "Attached")], method="filter_receipt"
    )
    customer = filters.CharFilter(field_name="customer__name", lookup_expr="icontains")
    office = filters.CharFilter(field_name="customer__office__name", lookup_expr="icontains")
    phone = filters.CharFilter(method="filter_phone")
    date_from = filters.DateFilter(method="filter_date_from")
    date_to = filters.DateFilter(method="filter_date_to")

    class Meta:
        model = Issue
        fields = []

    def filter_state(self, queryset, name, value):
        return queryset.filter(returned_at__isnull=(value == "active"))

    def filter_receipt(self, queryset, name, value):
        if value == "attached":
            return queryset.exclude(receipt="")
        return queryset.filter(receipt="")

    def filter_phone(self, queryset, name, value):
        digits = normalize_phone(value)
        if not digits:
            return queryset
        return queryset.filter(dsl_service__phone_numbers__number__contains=digits).distinct()

    def filter_date_from(self, queryset, name, value):
        return queryset.filter(issued_at__gte=start_of_day(value))

    def filter_date_to(self, queryset, name, value):
        return queryset.filter(issued_at__lt=start_of_next_day(value))
