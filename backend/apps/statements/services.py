"""Builds the stock statements.

Every figure comes from the append-only stock movement log. A modem's status on any date is
the `to_status` of its last movement before that date, so opening and closing balances can be
rebuilt for any past period and always agree with the movements in between.
"""
from collections import defaultdict
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import OuterRef, Q, Subquery
from django.utils import timezone

from apps.core.dates import start_of_day, start_of_next_day
from apps.core.exceptions import DomainError
from apps.inventory.models import Modem, StockMovement
from apps.issuing.models import Issue

from . import periods
from .models import StockStatement

Status = Modem.Status

CATEGORIES = [
    (Status.IN_STOCK.value, "In stock (available)"),
    (Status.ISSUED.value, "In service with customers"),
    (Status.FAULTY.value, "Faulty"),
    (Status.UNDER_REPAIR.value, "Under repair"),
    (Status.RETIRED.value, "Retired (written off)"),
]
HELD = [key for key, _ in CATEGORIES if key != Status.RETIRED.value]

TRANSITIONS = [
    (("", "in_stock"), "Receipts (purchases)"),
    (("in_stock", "issued"), "Issued to customers"),
    (("issued", "in_stock"), "Returned in good condition"),
    (("issued", "faulty"), "Returned faulty"),
    (("in_stock", "faulty"), "Found faulty in store"),
    (("in_stock", "under_repair"), "Sent for repair from stock"),
    (("faulty", "under_repair"), "Faulty modems sent for repair"),
    (("under_repair", "in_stock"), "Repaired and returned to stock"),
    (("under_repair", "faulty"), "Repair failed, marked faulty"),
    (("in_stock", "retired"), "Retired from stock"),
    (("faulty", "retired"), "Faulty modems retired"),
    (("under_repair", "retired"), "Retired after repair attempt"),
]
TRANSITION_LABELS = dict(TRANSITIONS)
TRANSITION_ORDER = {key: index for index, (key, _) in enumerate(TRANSITIONS)}

BASIS = [
    "Prepared from the append-only stock movement log. Opening and closing balances are rebuilt "
    "from the last recorded movement of each modem.",
    "Cost is the purchase cost recorded for each serial-numbered unit (specific identification). "
    "Units with no recorded cost are counted but carry no value.",
    "Inventories are carried at the lower of cost and net realisable value (IAS 2 and IPSAS 12). "
    "Faulty and under-repair units are listed for impairment review. This system posts no write-down.",
    "Equipment issued to customers remains the property of the corporation. Whether it is classified "
    "as inventory or as property, plant and equipment is decided by the finance office.",
]


# ---- small helpers ----------------------------------------------------------------------

def _bucket():
    return {"qty": 0, "value": Decimal("0"), "uncosted": 0}


def _add(bucket, cost):
    bucket["qty"] += 1
    if cost is None:
        bucket["uncosted"] += 1
    else:
        bucket["value"] += cost


def _money(value):
    return f"{Decimal(value).quantize(Decimal('0.01')):.2f}"


def _out(bucket):
    return {"qty": bucket["qty"], "value": _money(bucket["value"])}


def _sum_buckets(buckets):
    total = _bucket()
    for b in buckets:
        total["qty"] += b["qty"]
        total["value"] += b["value"]
        total["uncosted"] += b["uncosted"]
    return total


def _status_snapshot(instant):
    """{modem_id: (status, since)} just before `instant`, from each modem's last movement."""
    latest = StockMovement.objects.filter(modem=OuterRef("pk"), timestamp__lt=instant).order_by(
        "-timestamp", "-id"
    )
    rows = (
        Modem.objects.annotate(
            last_status=Subquery(latest.values("to_status")[:1]),
            last_time=Subquery(latest.values("timestamp")[:1]),
        )
        .filter(last_status__isnull=False)
        .values_list("id", "last_status", "last_time")
    )
    return {pk: (status, since) for pk, status, since in rows}


def _balances(snapshot, info):
    result = {key: _bucket() for key, _ in CATEGORIES}
    for modem_id, (status, _) in snapshot.items():
        _add(result[status], info[modem_id]["cost"])
    return result


def _transition_matrix(t0, t1):
    """{(from_status, to_status): [modem ids]} for movements in [t0, t1). Same-status notes are skipped."""
    matrix = defaultdict(list)
    rows = StockMovement.objects.filter(timestamp__gte=t0, timestamp__lt=t1).values_list(
        "modem_id", "from_status", "to_status"
    )
    for modem_id, from_status, to_status in rows.iterator():
        if from_status != to_status:
            matrix[(from_status, to_status)].append(modem_id)
    return matrix


def _flows(matrix, info):
    flows = {key: {"receipts": _bucket(), "in": _bucket(), "out": _bucket()} for key, _ in CATEGORIES}
    for (from_status, to_status), ids in matrix.items():
        for modem_id in ids:
            cost = info[modem_id]["cost"]
            if from_status == "":
                _add(flows[to_status]["receipts"], cost)
            else:
                _add(flows[from_status]["out"], cost)
                _add(flows[to_status]["in"], cost)
    return flows


def _roll_forward(opening, closing, flows, matrix, info):
    rows, ok = [], True
    for key, label in CATEGORIES:
        f = flows[key]
        qty_ok = opening[key]["qty"] + f["receipts"]["qty"] + f["in"]["qty"] - f["out"]["qty"] == closing[key]["qty"]
        value_ok = (
            opening[key]["value"] + f["receipts"]["value"] + f["in"]["value"] - f["out"]["value"]
            == closing[key]["value"]
        )
        ok = ok and qty_ok and value_ok
        rows.append(
            {
                "key": key,
                "label": label,
                "opening": _out(opening[key]),
                "receipts": _out(f["receipts"]),
                "transfers_in": _out(f["in"]),
                "transfers_out": _out(f["out"]),
                "closing": _out(closing[key]),
                "reconciled": qty_ok and value_ok,
            }
        )
    retired = _bucket()
    for (from_status, to_status), ids in matrix.items():
        if to_status == Status.RETIRED and from_status != Status.RETIRED:
            for modem_id in ids:
                _add(retired, info[modem_id]["cost"])
    held_open = _sum_buckets(opening[k] for k in HELD)
    held_close = _sum_buckets(closing[k] for k in HELD)
    receipts = _sum_buckets(flows[k]["receipts"] for k, _ in CATEGORIES)
    held_ok = (
        held_open["qty"] + receipts["qty"] - retired["qty"] == held_close["qty"]
        and held_open["value"] + receipts["value"] - retired["value"] == held_close["value"]
    )
    held_total = {
        "opening": _out(held_open),
        "receipts": _out(receipts),
        "retired": _out(retired),
        "closing": _out(held_close),
        "reconciled": held_ok,
    }
    return rows, held_total, ok and held_ok


def _movement_table(matrix, info):
    rows = []
    for (from_status, to_status), ids in matrix.items():
        b = _bucket()
        for modem_id in ids:
            _add(b, info[modem_id]["cost"])
        rows.append(
            {
                "label": TRANSITION_LABELS.get((from_status, to_status), f"{from_status} to {to_status}"),
                "from": from_status,
                "to": to_status,
                "qty": b["qty"],
                "value": _money(b["value"]),
                "uncosted": b["uncosted"],
                "_order": TRANSITION_ORDER.get((from_status, to_status), 99),
            }
        )
    rows.sort(key=lambda r: (r["_order"], r["label"]))
    for r in rows:
        del r["_order"]
    return rows


def _month_rows(start, end, info):
    rows = []
    for first, last in periods.months_in_range(start, end):
        t0, t1 = start_of_day(max(first, start)), start_of_next_day(min(last, end))
        matrix = _transition_matrix(t0, t1)
        closing = _balances(_status_snapshot(t1), info)
        receipts, issued, returned, retired = _bucket(), _bucket(), _bucket(), _bucket()
        for (from_status, to_status), ids in matrix.items():
            target = None
            if from_status == "":
                target = receipts
            elif (from_status, to_status) == ("in_stock", "issued"):
                target = issued
            elif from_status == "issued":
                target = returned
            elif to_status == "retired":
                target = retired
            for modem_id in ids:
                if target is not None:
                    _add(target, info[modem_id]["cost"])
        held = _sum_buckets(closing[k] for k in HELD)
        rows.append(
            {
                "label": first.strftime("%b %Y"),
                "receipts_qty": receipts["qty"],
                "receipts_value": _money(receipts["value"]),
                "issued_qty": issued["qty"],
                "returned_qty": returned["qty"],
                "retired_qty": retired["qty"],
                "retired_value": _money(retired["value"]),
                "closing_in_stock_qty": closing["in_stock"]["qty"],
                "closing_held_value": _money(held["value"]),
            }
        )
    return rows


def _valuation_by_model(snapshot, info):
    models = defaultdict(lambda: {key: _bucket() for key, _ in CATEGORIES})
    for modem_id, (status, _) in snapshot.items():
        _add(models[info[modem_id]["model"]][status], info[modem_id]["cost"])
    rows = []
    for name in sorted(models):
        buckets = models[name]
        held = _sum_buckets(buckets[k] for k in HELD)
        rows.append(
            {
                "model_name": name,
                **{key: buckets[key]["qty"] for key, _ in CATEGORIES},
                "held_qty": held["qty"],
                "held_value": _money(held["value"]),
                "uncosted": held["uncosted"],
            }
        )
    return rows


def _ageing(snapshot, info, end):
    buckets = {label: _bucket() for label in periods.AGEING_BUCKETS}
    for modem_id, (status, _) in snapshot.items():
        if status == Status.IN_STOCK:
            days = max((end - info[modem_id]["received"]).days, 0)
            _add(buckets[periods.age_bucket(days)], info[modem_id]["cost"])
    return [{"bucket": label, **_out(buckets[label])} for label in periods.AGEING_BUCKETS]


def _write_offs(t0, t1, info):
    movements = (
        StockMovement.objects.filter(timestamp__gte=t0, timestamp__lt=t1, to_status=Status.RETIRED)
        .exclude(from_status=Status.RETIRED)
        .select_related("modem", "performed_by")
        .order_by("timestamp", "id")
    )
    return [
        {
            "serial": m.modem.serial_number,
            "model": m.modem.model_name,
            "from_status": m.from_status,
            "cost": _money(info[m.modem_id]["cost"]) if info[m.modem_id]["cost"] is not None else "",
            "date": timezone.localtime(m.timestamp).strftime("%d-%m-%Y"),
            "by": m.performed_by.username,
            "note": m.note,
        }
        for m in movements
    ]


def _impairment_review(snapshot, info, limit=500):
    items = [
        (since, modem_id, status)
        for modem_id, (status, since) in snapshot.items()
        if status in (Status.FAULTY, Status.UNDER_REPAIR)
    ]
    items.sort(key=lambda item: item[0])
    rows = [
        {
            "serial": info[modem_id]["serial"],
            "model": info[modem_id]["model"],
            "status": status,
            "cost": _money(info[modem_id]["cost"]) if info[modem_id]["cost"] is not None else "",
            "since": timezone.localtime(since).strftime("%d-%m-%Y"),
        }
        for since, modem_id, status in items[:limit]
    ]
    return rows, len(items) > limit


# ---- public API -------------------------------------------------------------------------

def build_statement(period_type, start, end, label):
    """Compute every section of the statement for the inclusive date range start..end."""
    t0, t1 = start_of_day(start), start_of_next_day(end)
    info = {
        pk: {"cost": cost, "model": model, "serial": serial, "received": received}
        for pk, cost, model, serial, received in Modem.objects.values_list(
            "id", "unit_cost", "model_name", "serial_number", "received_at"
        )
    }
    opening_snapshot, closing_snapshot = _status_snapshot(t0), _status_snapshot(t1)
    opening, closing = _balances(opening_snapshot, info), _balances(closing_snapshot, info)
    matrix = _transition_matrix(t0, t1)
    flows = _flows(matrix, info)
    roll_forward, held_total, reconciled = _roll_forward(opening, closing, flows, matrix, info)

    held_closing = _sum_buckets(closing[k] for k in HELD)
    impairment, truncated = _impairment_review(closing_snapshot, info)
    pending_receipts = Issue.objects.filter(issued_at__lt=t1).filter(
        Q(receipt="") | Q(receipt_uploaded_at__gte=t1)
    ).count()
    issues_in_period = Issue.objects.filter(issued_at__gte=t0, issued_at__lt=t1)
    returns_in_period = Issue.objects.filter(returned_at__gte=t0, returned_at__lt=t1)

    return {
        "meta": {
            "period_type": period_type,
            "label": label,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "partial": end >= timezone.localdate(),
            "currency": settings.CURRENCY,
            "fiscal_year_start_month": settings.FISCAL_YEAR_START_MONTH,
            "basis": BASIS,
        },
        "summary": {
            "in_stock_qty": closing["in_stock"]["qty"],
            "in_stock_value": _money(closing["in_stock"]["value"]),
            "held_qty": held_closing["qty"],
            "held_value": _money(held_closing["value"]),
            "reconciled": reconciled,
            "uncosted_units": held_closing["uncosted"],
            "pending_receipts": pending_receipts,
        },
        "roll_forward": roll_forward,
        "held_total": held_total,
        "movements": _movement_table(matrix, info),
        "activity": {
            "new_installations": issues_in_period.filter(issue_type=Issue.IssueType.NEW_INSTALLATION).count(),
            "replacements": issues_in_period.filter(issue_type=Issue.IssueType.REPLACEMENT).count(),
            "returned_good": returns_in_period.filter(return_condition=Issue.ReturnCondition.GOOD).count(),
            "returned_faulty": returns_in_period.filter(return_condition=Issue.ReturnCondition.FAULTY).count(),
        },
        "by_month": _month_rows(start, end, info) if period_type == "year" else [],
        "valuation_by_model": _valuation_by_model(closing_snapshot, info),
        "ageing": _ageing(closing_snapshot, info, end),
        "write_offs": _write_offs(t0, t1, info),
        "impairment_review": impairment,
        "impairment_truncated": truncated,
        "controls": {
            "reconciliation_ok": reconciled,
            "uncosted_units_closing": held_closing["uncosted"],
            "pending_receipts_at_end": pending_receipts,
        },
    }


def period_for(period_type, year, month=None):
    """Return (start, end, label) for a calendar month or a fiscal year."""
    if period_type == "month":
        start, end = periods.month_bounds(year, month)
        return start, end, start.strftime("%B %Y")
    first_month = settings.FISCAL_YEAR_START_MONTH
    start, end = periods.fiscal_year_bounds(year, first_month)
    return start, end, f"FY {periods.fiscal_year_label(year, first_month)}"


@transaction.atomic
def prepare_statement(*, period_type, year, month, user):
    """Create or refresh the draft statement for a period."""
    start, end, label = period_for(period_type, year, month)
    if start > timezone.localdate():
        raise DomainError("That period has not started yet.", "year")
    existing = StockStatement.objects.select_for_update().filter(period_type=period_type, period_start=start).first()
    if existing and existing.state == StockStatement.State.APPROVED:
        raise DomainError(f"The statement for {label} is already approved and locked.", "year")
    data = build_statement(period_type, start, end, label)
    if existing:
        existing.data, existing.prepared_by, existing.prepared_at = data, user, timezone.now()
        existing.save()
        return existing
    return StockStatement.objects.create(
        period_type=period_type, period_start=start, period_end=end, label=label, data=data, prepared_by=user
    )


@transaction.atomic
def approve_statement(*, statement, user):
    """Rebuild the figures one last time, then lock the statement."""
    statement = StockStatement.objects.select_for_update().get(pk=statement.pk)
    if statement.state == StockStatement.State.APPROVED:
        raise DomainError("This statement is already approved.")
    if statement.period_end >= timezone.localdate():
        raise DomainError(f"The period has not ended yet. Approve {statement.label} after {statement.period_end:%d-%m-%Y}.")
    if statement.prepared_by_id == user.pk and not settings.ALLOW_SELF_APPROVAL:
        raise DomainError(
            "The person who prepared a statement cannot approve it. Ask another administrator, or set "
            "ALLOW_SELF_APPROVAL=true for a one-person office."
        )
    data = build_statement(statement.period_type, statement.period_start, statement.period_end, statement.label)
    if not data["controls"]["reconciliation_ok"]:
        raise DomainError("The roll-forward does not reconcile, so the statement cannot be approved.")
    StockStatement.objects.filter(pk=statement.pk, state=StockStatement.State.DRAFT).update(
        data=data, state=StockStatement.State.APPROVED, approved_by=user, approved_at=timezone.now()
    )
    return StockStatement.objects.get(pk=statement.pk)


def csv_rows(data):
    """Flatten a statement for CSV export: (section, line, quantity, value, detail)."""
    rows = []
    for r in data["roll_forward"]:
        for part, title in (("opening", "Opening"), ("receipts", "Receipts"), ("transfers_in", "Transfers in"), ("transfers_out", "Transfers out"), ("closing", "Closing")):
            rows.append(("Roll-forward", f"{r['label']}: {title}", r[part]["qty"], r[part]["value"], ""))
    for part in ("opening", "receipts", "retired", "closing"):
        rows.append(("Total held (excluding retired)", part.title(), data["held_total"][part]["qty"], data["held_total"][part]["value"], ""))
    for m in data["movements"]:
        rows.append(("Movements", m["label"], m["qty"], m["value"], f"{m['uncosted']} without cost" if m["uncosted"] else ""))
    for m in data["by_month"]:
        rows.append(("By month", m["label"], m["closing_in_stock_qty"], m["closing_held_value"],
                     f"receipts {m['receipts_qty']}, issued {m['issued_qty']}, returned {m['returned_qty']}, retired {m['retired_qty']}"))
    for v in data["valuation_by_model"]:
        rows.append(("Valuation by model", v["model_name"], v["held_qty"], v["held_value"], f"{v['uncosted']} without cost" if v["uncosted"] else ""))
    for a in data["ageing"]:
        rows.append(("Ageing of stock in store", a["bucket"], a["qty"], a["value"], ""))
    for w in data["write_offs"]:
        rows.append(("Write-offs", w["serial"], 1, w["cost"], f"{w['model']}; {w['date']}; {w['by']}; {w['note']}"))
    for i in data["impairment_review"]:
        rows.append(("Impairment review", i["serial"], 1, i["cost"], f"{i['model']}; {i['status']} since {i['since']}"))
    return rows
