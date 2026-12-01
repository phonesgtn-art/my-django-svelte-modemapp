from django.db.models import Prefetch
from rest_framework import viewsets

from apps.issuing.models import Issue

from .filters import CustomerFilter, DslServiceFilter, OfficeFilter
from .models import Customer, DslService, Office
from .serializers import CustomerSerializer, DslServiceSerializer, OfficeSerializer


class OfficeViewSet(viewsets.ModelViewSet):
    queryset = Office.objects.all()
    serializer_class = OfficeSerializer
    filterset_class = OfficeFilter
    ordering_fields = ["name", "category"]
    write_capability = "customers.write"


class CustomerViewSet(viewsets.ModelViewSet):
    queryset = Customer.objects.select_related("office")
    serializer_class = CustomerSerializer
    filterset_class = CustomerFilter
    ordering_fields = ["name", "office__name"]
    write_capability = "customers.write"


class DslServiceViewSet(viewsets.ModelViewSet):
    queryset = DslService.objects.select_related("customer__office").prefetch_related(
        "phone_numbers",
        Prefetch(
            "issues",
            queryset=Issue.objects.filter(returned_at__isnull=True).select_related("modem"),
            to_attr="active_issues",
        ),
    )
    serializer_class = DslServiceSerializer
    filterset_class = DslServiceFilter
    ordering_fields = ["id", "customer__name", "status"]
    write_capability = "customers.write"
