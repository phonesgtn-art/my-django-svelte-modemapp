from django.conf import settings
from django.db import transaction
from django.db.models import Count
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.csv_utils import csv_response
from apps.inventory.models import Modem, StockMovement

from . import services
from .models import StockStatement
from .serializers import (
    GenerateSerializer,
    SetCostSerializer,
    StatementDetailSerializer,
    StatementSerializer,
)


class StatementViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = StockStatement.objects.select_related("prepared_by", "approved_by")
    filterset_fields = ["period_type", "state"]
    write_capability = "statements.prepare"

    def get_serializer_class(self):
        return StatementDetailSerializer if self.action == "retrieve" else StatementSerializer

    @action(detail=False, methods=["get"], url_path="config")
    def period_config(self, request):
        return Response(
            {
                "currency": settings.CURRENCY,
                "fiscal_year_start_month": settings.FISCAL_YEAR_START_MONTH,
                "allow_self_approval": settings.ALLOW_SELF_APPROVAL,
            }
        )

    @action(detail=False, methods=["post"])
    def generate(self, request):
        """Prepare (or refresh) the draft for a month or fiscal year."""
        data = GenerateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        statement = services.prepare_statement(
            period_type=data.validated_data["period_type"],
            year=data.validated_data["year"],
            month=data.validated_data.get("month"),
            user=request.user,
        )
        return Response(StatementDetailSerializer(statement).data, status=201)

    @action(detail=True, methods=["post"], write_capability="statements.approve")
    def approve(self, request, pk=None):
        statement = services.approve_statement(statement=self.get_object(), user=request.user)
        return Response(StatementDetailSerializer(statement).data)

    @action(detail=True, methods=["get"])
    def export(self, request, pk=None):
        statement = self.get_object()
        name = f"stock-statement-{statement.period_type}-{statement.period_start:%Y-%m}.csv"
        return csv_response(name, ["section", "line", "quantity", "value", "detail"], services.csv_rows(statement.data))


class UncostedView(APIView):
    """Models that still have units without a purchase cost."""

    def get(self, request):
        rows = (
            Modem.objects.filter(unit_cost__isnull=True)
            .order_by("model_name")
            .values("model_name")
            .annotate(count=Count("id"))
        )
        return Response(list(rows))


class SetCostView(APIView):
    """Set the purchase cost on units of one model that have none. Each change is logged."""

    write_capability = "inventory.cost"

    def post(self, request):
        data = SetCostSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        cost = data.validated_data["unit_cost"]
        with transaction.atomic():
            modems = list(
                Modem.objects.select_for_update().filter(
                    model_name=data.validated_data["model_name"], unit_cost__isnull=True
                )
            )
            Modem.objects.filter(pk__in=[m.pk for m in modems]).update(unit_cost=cost)
            StockMovement.objects.bulk_create(
                [
                    StockMovement(
                        modem=m,
                        movement_type=StockMovement.MovementType.STATUS_CHANGE,
                        from_status=m.status,
                        to_status=m.status,
                        note=f"Unit cost set to {cost}",
                        performed_by=request.user,
                    )
                    for m in modems
                ]
            )
        return Response({"updated": len(modems)})
