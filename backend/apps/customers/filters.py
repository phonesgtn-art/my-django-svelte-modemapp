from django.db.models import Q
from django_filters import rest_framework as filters

from .models import Customer, DslService, Office
from .validators import normalize_phone


class OfficeFilter(filters.FilterSet):
    search = filters.CharFilter(field_name="name", lookup_expr="icontains")

    class Meta:
        model = Office
        fields = ["category"]


class CustomerFilter(filters.FilterSet):
    search = filters.CharFilter(method="filter_search")
    office = filters.CharFilter(field_name="office__name", lookup_expr="icontains")
    phone = filters.CharFilter(method="filter_phone")

    class Meta:
        model = Customer
        fields = ["is_active"]

    def filter_search(self, queryset, name, value):
        return queryset.filter(Q(name__icontains=value) | Q(contact_person__icontains=value))

    def filter_phone(self, queryset, name, value):
        digits = normalize_phone(value)
        if not digits:
            return queryset
        return queryset.filter(dsl_services__phone_numbers__number__contains=digits).distinct()


class DslServiceFilter(filters.FilterSet):
    search = filters.CharFilter(method="filter_search")
    phone = filters.CharFilter(method="filter_phone")
    customer = filters.CharFilter(field_name="customer__name", lookup_expr="icontains")
    office = filters.CharFilter(field_name="customer__office__name", lookup_expr="icontains")

    class Meta:
        model = DslService
        fields = ["service_type", "status"]

    def filter_search(self, queryset, name, value):
        condition = Q(customer__name__icontains=value) | Q(customer__office__name__icontains=value)
        digits = normalize_phone(value)
        if digits:
            condition |= Q(phone_numbers__number__contains=digits)
        return queryset.filter(condition).distinct()

    def filter_phone(self, queryset, name, value):
        digits = normalize_phone(value)
        if not digits:
            return queryset
        return queryset.filter(phone_numbers__number__contains=digits).distinct()
