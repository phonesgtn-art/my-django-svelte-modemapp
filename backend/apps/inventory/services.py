"""Stock operations. Every change to a modem's status goes through here and is logged."""
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.utils import timezone

from apps.core.exceptions import DomainError

from .models import Modem, StockMovement

Status = Modem.Status
MovementType = StockMovement.MovementType

# Manual status changes. Issued modems leave that status only through a recorded return.
ALLOWED_MANUAL_TRANSITIONS = {
    Status.IN_STOCK: {Status.FAULTY, Status.UNDER_REPAIR, Status.RETIRED},
    Status.FAULTY: {Status.UNDER_REPAIR, Status.RETIRED},
    Status.UNDER_REPAIR: {Status.IN_STOCK, Status.FAULTY, Status.RETIRED},
    Status.ISSUED: set(),
    Status.RETIRED: set(),
}


def lock_modem(pk):
    return Modem.objects.select_for_update().get(pk=pk)


def record_status_change(
    modem, to_status, movement_type, user, *, customer=None, dsl_service=None, reference="", note=""
):
    """Set the modem status and append the matching log entry."""
    from_status = modem.status
    modem.status = to_status
    modem.save(update_fields=["status", "updated_at"])
    return StockMovement.objects.create(
        modem=modem,
        movement_type=movement_type,
        from_status=from_status,
        to_status=to_status,
        customer=customer,
        dsl_service=dsl_service,
        reference=reference,
        note=note,
        performed_by=user,
    )


@transaction.atomic
def receive_modem(
    *, serial_number, model_name, user, received_at=None, notes="", unit_cost=None, supplier="", grn_no=""
):
    try:
        modem = Modem.objects.create(
            serial_number=serial_number,
            model_name=model_name,
            status=Status.IN_STOCK,
            received_at=received_at or timezone.localdate(),
            unit_cost=unit_cost,
            supplier=supplier,
            grn_no=grn_no,
            notes=notes,
        )
    except IntegrityError:
        raise DomainError(f"Serial number {serial_number} already exists.", "serial_number")
    StockMovement.objects.create(
        modem=modem,
        movement_type=MovementType.RECEIPT,
        from_status="",
        to_status=Status.IN_STOCK,
        note=notes,
        performed_by=user,
    )
    return modem


@transaction.atomic
def change_status(*, modem, new_status, user, note=""):
    modem = lock_modem(modem.pk)
    if new_status not in ALLOWED_MANUAL_TRANSITIONS[modem.status]:
        if modem.status == Status.ISSUED:
            raise DomainError(
                f"Modem {modem.serial_number} is issued. Record its return before changing its status.",
                "status",
            )
        raise DomainError(
            f"A modem that is '{modem.get_status_display()}' cannot be set to "
            f"'{Status(new_status).label}'.",
            "status",
        )
    record_status_change(modem, new_status, MovementType.STATUS_CHANGE, user, note=note)
    return modem


def stock_summary():
    """Counts per modem model and status, with low-stock flags."""
    threshold = settings.LOW_STOCK_THRESHOLD
    rows = Modem.objects.order_by("model_name").values("model_name", "status").annotate(n=Count("id"))
    by_model = {}
    totals = {status: 0 for status in Status.values}
    for row in rows:
        entry = by_model.setdefault(
            row["model_name"], {"model_name": row["model_name"], **{s: 0 for s in Status.values}}
        )
        entry[row["status"]] = row["n"]
        totals[row["status"]] += row["n"]
    models_list = list(by_model.values())
    for entry in models_list:
        entry["total"] = sum(entry[s] for s in Status.values)
        entry["low_stock"] = entry[Status.IN_STOCK] <= threshold
    totals["total"] = sum(totals.values())
    return {
        "threshold": threshold,
        "totals": totals,
        "low_stock": totals[Status.IN_STOCK] <= threshold,
        "by_model": models_list,
    }
