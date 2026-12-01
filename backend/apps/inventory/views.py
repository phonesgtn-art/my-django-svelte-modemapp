from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.csv_utils import csv_response
from apps.issuing.models import Issue

from . import services
from .filters import ModemFilter, MovementFilter
from .importing import ImportRejected, import_modems
from .models import Modem, StockMovement
from .serializers import ChangeStatusSerializer, ModemSerializer, MovementSerializer

MOVEMENT_RELATED = ("modem", "customer__office", "performed_by", "dsl_service")


class ModemViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Modem.objects.all()
    serializer_class = ModemSerializer
    filterset_class = ModemFilter
    ordering_fields = ["serial_number", "model_name", "status", "received_at"]
    write_capability = "inventory.write"

    def create(self, request, *args, **kwargs):
        """Receive a new modem into stock."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        modem = services.receive_modem(**serializer.validated_data, user=request.user)
        return Response(self.get_serializer(modem).data, status=201)

    @action(detail=False, methods=["get"])
    def available(self, request):
        """Modems the store keeper can issue: in stock only, never under repair."""
        queryset = self.filter_queryset(Modem.objects.available_for_issue())
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @action(detail=True, methods=["post"], url_path="change-status", write_capability="inventory.status")
    def change_status(self, request, pk=None):
        modem = self.get_object()
        serializer = ChangeStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        modem = services.change_status(
            modem=modem,
            new_status=serializer.validated_data["status"],
            user=request.user,
            note=serializer.validated_data["note"],
        )
        return Response(self.get_serializer(modem).data)

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        """Full utilization history: receipt, every issue, return, repair and status change."""
        modem = self.get_object()
        movements = StockMovement.objects.filter(modem=modem).select_related(*MOVEMENT_RELATED)
        movements = movements.prefetch_related("dsl_service__phone_numbers")
        return Response(
            {
                "modem": self.get_serializer(modem).data,
                "movements": MovementSerializer(movements, many=True).data,
            }
        )

    @action(detail=False, methods=["get"])
    def export(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        rows = (
            (m.serial_number, m.model_name, m.status, m.received_at.isoformat(), m.notes,
             m.unit_cost, m.supplier, m.grn_no)
            for m in queryset.iterator()
        )
        return csv_response(
            "modems.csv",
            ["serial_number", "model_name", "status", "received_at", "notes", "unit_cost", "supplier", "grn_no"],
            rows,
        )

    @action(detail=False, methods=["post"], url_path="import", parser_classes=[MultiPartParser])
    def import_csv(self, request):
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": ["Choose a CSV file to import."]})
        try:
            count = import_modems(upload, request.user)
        except ImportRejected as rejected:
            return Response(
                {
                    "detail": f"Import rejected: {len(rejected.errors)} row(s) have errors. "
                    "No modems were imported.",
                    "errors": rejected.errors[:100],
                },
                status=400,
            )
        return Response({"imported": count}, status=201)


class MovementViewSet(viewsets.ReadOnlyModelViewSet):
    """The stock movement log. It is read-only through the API."""

    queryset = StockMovement.objects.select_related(*MOVEMENT_RELATED).prefetch_related(
        "dsl_service__phone_numbers"
    )
    serializer_class = MovementSerializer
    filterset_class = MovementFilter
    ordering_fields = ["timestamp", "modem__serial_number", "movement_type"]

    @action(detail=False, methods=["get"])
    def export(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        header = [
            "timestamp", "serial_number", "movement_type", "from_status", "to_status",
            "customer", "office", "phone_numbers", "reference", "note", "performed_by",
        ]
        rows = (
            (
                m.timestamp.isoformat(), m.modem.serial_number, m.movement_type, m.from_status,
                m.to_status, m.customer.name if m.customer_id else "",
                m.customer.office.name if m.customer_id else "",
                " ".join(m.dsl_service.phone_list) if m.dsl_service_id else "",
                m.reference, m.note, m.performed_by.username,
            )
            for m in queryset.iterator()
        )
        return csv_response("stock-movements.csv", header, rows)


class StockSummaryView(APIView):
    def get(self, request):
        data = services.stock_summary()
        data["pending_receipts"] = Issue.objects.filter(receipt="").count()
        return Response(data)
