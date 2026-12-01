import mimetypes
from collections import defaultdict

from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import render
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.csv_utils import csv_response
from apps.core.dates import start_of_day, start_of_next_day
from apps.customers.models import DslService
from apps.customers.validators import normalize_phone
from apps.inventory.models import Modem

from . import services
from .advice_note import build_context
from .filters import IssueFilter
from .models import Issue
from .serializers import (
    IssueCreateSerializer,
    IssueSerializer,
    ReplaceSerializer,
    ReturnSerializer,
)


class IssueViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    queryset = (
        Issue.objects.select_related(
            "modem", "customer__office", "dsl_service", "issued_by", "received_by", "replaces__modem",
            "receipt_uploaded_by",
        )
        .prefetch_related("dsl_service__phone_numbers")
    )
    serializer_class = IssueSerializer
    filterset_class = IssueFilter
    ordering_fields = ["issued_at", "returned_at", "modem__serial_number", "customer__name"]
    write_capability = "issuing.write"

    def create(self, request, *args, **kwargs):
        """Issue a modem for a new installation."""
        data = IssueCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        issue = services.issue_new_modem(
            modem=data.validated_data["modem"],
            dsl_service=data.validated_data["dsl_service"],
            user=request.user,
            notes=data.validated_data["notes"],
            accessories=data.validated_data["accessories"],
        )
        return Response(IssueSerializer(issue).data, status=201)

    @action(detail=False, methods=["post"])
    def replace(self, request):
        """Replacement workflow: return the faulty modem and issue another on the same line."""
        data = ReplaceSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        new_issue = services.replace_faulty_modem(
            issue=data.validated_data["issue"],
            replacement_modem=data.validated_data["replacement_modem"],
            user=request.user,
            notes=data.validated_data["notes"],
            accessories=data.validated_data["accessories"],
        )
        return Response(IssueSerializer(new_issue).data, status=201)

    @action(detail=True, methods=["post"], url_path="return")
    def return_modem(self, request, pk=None):
        issue = self.get_object()
        data = ReturnSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        issue = services.return_modem(
            issue=issue,
            condition=data.validated_data["condition"],
            user=request.user,
            notes=data.validated_data["notes"],
        )
        return Response(IssueSerializer(issue).data)

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="receipt",
        parser_classes=[MultiPartParser],
        write_capability="issuing.write",
    )
    def receipt(self, request, pk=None):
        """GET streams the signed receipt. POST attaches it (administrators may replace it)."""
        issue = self.get_object()
        if request.method == "POST":
            upload = request.FILES.get("receipt")
            if upload is None:
                raise ValidationError({"receipt": ["Choose the signed receipt file."]})
            issue = services.attach_receipt(
                issue=issue,
                upload=upload,
                user=request.user,
                allow_replace=request.user.has_capability("users.manage"),
            )
            return Response(IssueSerializer(issue).data)
        if not issue.receipt:
            raise NotFound("No receipt is attached to this issue yet.")
        content_type = mimetypes.guess_type(issue.receipt.name)[0] or "application/octet-stream"
        response = FileResponse(issue.receipt.open("rb"), content_type=content_type)
        response["X-Content-Type-Options"] = "nosniff"
        return response

    @action(detail=True, methods=["get"], url_path="delivery-note")
    def delivery_note(self, request, pk=None):
        """Printable NTC Service Advice Note, filled in from the issue, for the customer to sign."""
        issue = self.get_object()
        return render(request, "issuing/delivery_note.html", build_context(issue))

    @action(detail=False, methods=["get"])
    def export(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        header = [
            "id", "serial_number", "issue_type", "customer", "office", "phone_numbers",
            "issued_at", "issued_by", "replaces_serial", "returned_at", "return_condition",
            "receipt_status",
        ]
        rows = (
            (
                i.pk, i.modem.serial_number, i.issue_type, i.customer.name, i.customer.office.name,
                " ".join(i.dsl_service.phone_list), i.issued_at.isoformat(), i.issued_by.username,
                i.replaces.modem.serial_number if i.replaces_id else "",
                i.returned_at.isoformat() if i.returned_at else "", i.return_condition,
                i.receipt_status,
            )
            for i in queryset.iterator()
        )
        return csv_response("issues.csv", header, rows)


class ReportQuerySerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    customer = serializers.CharField(required=False)
    office = serializers.CharField(required=False)


def _counts():
    return {"new_installations": 0, "replacements": 0, "faulty_returns": 0}


class ActivityReportView(APIView):
    """Issues, replacements and faulty returns by month and by customer."""

    def get(self, request):
        query = ReportQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        p = query.validated_data

        base = Issue.objects.select_related("customer__office")
        if p.get("customer"):
            base = base.filter(customer__name__icontains=p["customer"])
        if p.get("office"):
            base = base.filter(customer__office__name__icontains=p["office"])
        issued = base
        returned_faulty = base.filter(return_condition=Issue.ReturnCondition.FAULTY)
        if p.get("date_from"):
            issued = issued.filter(issued_at__gte=start_of_day(p["date_from"]))
            returned_faulty = returned_faulty.filter(returned_at__gte=start_of_day(p["date_from"]))
        if p.get("date_to"):
            issued = issued.filter(issued_at__lt=start_of_next_day(p["date_to"]))
            returned_faulty = returned_faulty.filter(returned_at__lt=start_of_next_day(p["date_to"]))

        totals = _counts()
        by_period = defaultdict(_counts)
        by_customer = {}

        def add(issue, when, kind):
            totals[kind] += 1
            by_period[timezone.localtime(when).strftime("%Y-%m")][kind] += 1
            row = by_customer.setdefault(
                issue.customer_id,
                {"customer": issue.customer.name, "office": issue.customer.office.name, **_counts()},
            )
            row[kind] += 1

        for issue in issued:
            kind = (
                "replacements"
                if issue.issue_type == Issue.IssueType.REPLACEMENT
                else "new_installations"
            )
            add(issue, issue.issued_at, kind)
        for issue in returned_faulty:
            add(issue, issue.returned_at, "faulty_returns")

        return Response(
            {
                "totals": totals,
                "by_period": [{"period": k, **v} for k, v in sorted(by_period.items())],
                "by_customer": sorted(by_customer.values(), key=lambda r: (r["office"], r["customer"])),
            }
        )


class SearchView(APIView):
    """Global search by modem serial number, phone number, customer or office."""

    def get(self, request):
        term = request.query_params.get("q", "").strip()
        if len(term) < 2:
            return Response({"modems": [], "services": []})
        modems = Modem.objects.filter(serial_number__icontains=term)[:6]
        condition = Q(customer__name__icontains=term) | Q(customer__office__name__icontains=term)
        digits = normalize_phone(term)
        if digits:
            condition |= Q(phone_numbers__number__contains=digits)
        services_found = (
            DslService.objects.filter(condition)
            .distinct()
            .select_related("customer__office")
            .prefetch_related("phone_numbers")[:6]
        )
        return Response(
            {
                "modems": [
                    {
                        "id": m.pk,
                        "serial_number": m.serial_number,
                        "model_name": m.model_name,
                        "status": m.status,
                    }
                    for m in modems
                ],
                "services": [
                    {
                        "id": s.pk,
                        "customer_name": s.customer.name,
                        "office_name": s.customer.office.name,
                        "phone_numbers": s.phone_list,
                    }
                    for s in services_found
                ],
            }
        )
