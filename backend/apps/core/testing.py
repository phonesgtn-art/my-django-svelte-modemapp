"""Helpers shared by the test suites."""
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.customers.models import Customer, DslService, Office, PhoneNumber
from apps.inventory.models import Modem

PASSWORD = "Test-pass-12345"


def make_user(role=Role.STORE_KEEPER, username=None):
    """Create a user for the role. Calling it again for the same username returns that user."""
    username = username or f"{role}_user"
    existing = User.objects.filter(username=username).first()
    return existing or User.objects.create_user(username=username, password=PASSWORD, role=role)


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


def make_office(name="Divisional Office"):
    return Office.objects.create(name=name, category=Office.Category.GOVERNMENT)


def make_customer(office=None, name="Revenue Section"):
    return Customer.objects.create(office=office or make_office(), name=name)


def make_service(customer=None, phones=("0421111111",)):
    service = DslService.objects.create(customer=customer or make_customer())
    for number in phones:
        PhoneNumber.objects.create(dsl_service=service, number=number)
    return service


def make_modem(serial="SN0001", status=Modem.Status.IN_STOCK, model_name="ZXV10"):
    return Modem.objects.create(serial_number=serial, model_name=model_name, status=status)
