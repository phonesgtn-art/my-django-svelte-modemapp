from django_filters import rest_framework as filters

from apps.core.dates import start_of_day, start_of_next_day
from apps.customers.validators import normalize_phone

from .models import Modem, StockMovement


class ModemFilter(filters.FilterSet):
    """Customer, office and phone match any line the modem has ever been issued to."""

    serial = filters.CharFilter(field_name="serial_number", lookup_expr="icontains")
    model_name = filters.CharFilter(lookup_expr="icontains")
    status = filters.ChoiceFilter(choices=Modem.Status.choices)
    phone = filters.CharFilter(method="filter_phone")
    customer = filters.CharFilter(method="filter_customer")
    office = filters.CharFilter(method="filter_office")
    received_from = filters.DateFilter(field_name="received_at", lookup_expr="gte")
    received_to = filters.DateFilter(field_name="received_at", lookup_expr="lte")

    class Meta:
        model = Modem
        fields = []

    def filter_phone(self, queryset, name, value):
        digits = normalize_phone(value)
        if not digits:
            return queryset
        return queryset.filter(issues__dsl_service__phone_numbers__number__contains=digits).distinct()

    def filter_customer(self, queryset, name, value):
        return queryset.filter(issues__customer__name__icontains=value).distinct()

    def filter_office(self, queryset, name, value):
        return queryset.filter(issues__customer__office__name__icontains=value).distinct()


class MovementFilter(filters.FilterSet):
    serial = filters.CharFilter(field_name="modem__serial_number", lookup_expr="icontains")
    movement_type = filters.ChoiceFilter(choices=StockMovement.MovementType.choices)
    to_status = filters.ChoiceFilter(choices=Modem.Status.choices)
    user = filters.CharFilter(field_name="performed_by__username", lookup_expr="icontains")
    customer = filters.CharFilter(field_name="customer__name", lookup_expr="icontains")
    office = filters.CharFilter(field_name="customer__office__name", lookup_expr="icontains")
    phone = filters.CharFilter(method="filter_phone")
    date_from = filters.DateFilter(method="filter_date_from")
    date_to = filters.DateFilter(method="filter_date_to")

    class Meta:
        model = StockMovement
        fields = []

    def filter_phone(self, queryset, name, value):
        digits = normalize_phone(value)
        if not digits:
            return queryset
        return queryset.filter(dsl_service__phone_numbers__number__contains=digits).distinct()

    def filter_date_from(self, queryset, name, value):
        return queryset.filter(timestamp__gte=start_of_day(value))

    def filter_date_to(self, queryset, name, value):
        return queryset.filter(timestamp__lt=start_of_next_day(value))
