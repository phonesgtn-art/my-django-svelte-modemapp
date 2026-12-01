"""Builds the values printed on the NTC Service Advice Note for one issue."""
import base64
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from apps.customers.models import DslService

from .models import Issue

ASSETS = Path(__file__).parent / "assets"
CHECKED, UNCHECKED = "\u2611", "\u2610"


@lru_cache(maxsize=None)
def _data_uri(filename, mime):
    encoded = base64.b64encode((ASSETS / filename).read_bytes()).decode()
    return f"data:{mime};base64,{encoded}"


def _box(flag):
    return CHECKED if flag else UNCHECKED


def build_context(issue):
    """Flat dict of display strings. Request types the app does not track stay unticked."""
    customer = issue.customer
    office = customer.office
    service = issue.dsl_service
    modem = issue.modem
    phones = ", ".join(service.phone_list)
    local_issued = timezone.localtime(issue.issued_at)
    remarks = []
    if issue.replaces_id:
        remarks.append(f"Replaces faulty modem {issue.replaces.modem.serial_number}")
    if issue.notes:
        remarks.append(issue.notes)
    activation = service.activation_date
    kind = service.service_type
    return {
        "logo_ntc": _data_uri("ntc-logo.jpeg", "image/jpeg"),
        "logo_emblem": _data_uri("government-emblem.png", "image/png"),
        "org_name": settings.ORG_NAME,
        "org_unit": settings.ORG_UNIT,
        "org_address": settings.ORG_ADDRESS,
        "org_contact": settings.ORG_CONTACT,
        "advice_no": f"NTC-{issue.pk:06d}",
        "date": local_issued.strftime("%d-%m-%Y"),
        "req_new": _box(issue.issue_type == Issue.IssueType.NEW_INSTALLATION),
        "req_replacement": _box(issue.issue_type == Issue.IssueType.REPLACEMENT),
        "req_package": UNCHECKED,
        "req_shifting": UNCHECKED,
        "req_disconnection": UNCHECKED,
        "req_port": UNCHECKED,
        "svc_dsl": _box(kind == DslService.ServiceType.INTERNET),
        "svc_intranet": _box(kind == DslService.ServiceType.INTRANET),
        "svc_gpon": _box(kind == DslService.ServiceType.GPON),
        "svc_cir": _box(kind == DslService.ServiceType.CIR),
        "bandwidth": service.bandwidth_mbps or "",
        "sub_name": customer.contact_person or customer.name,
        "designation": customer.designation,
        "bps": customer.bps,
        "telephone": phones,
        "department": f"{customer.name}, {office.name}" if customer.contact_person else office.name,
        "address": customer.address or office.address,
        "equipment": modem.model_name,
        "quantity": "1",
        "serial": modem.serial_number,
        "remarks": "; ".join(remarks),
        "acc_power_adapter": _box("power_adapter" in issue.accessories),
        "acc_lan_cable": _box("lan_cable" in issue.accessories),
        "acc_line_cord": _box("line_cord" in issue.accessories),
        "acc_splitter": _box("splitter" in issue.accessories),
        "dept_code": office.code,
        "msag": service.msag_location,
        "slot_port": service.slot_port,
        "package": service.package,
        "file_no": service.file_no,
        "activation_date": activation.strftime("%d-%m-%Y") if activation else "",
    }
