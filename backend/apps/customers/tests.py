from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.accounts.models import Role
from apps.core.testing import client_for, make_customer, make_office, make_service, make_user
from apps.customers.models import Customer, DslService, PhoneNumber
from apps.customers.validators import normalize_phone


class PhoneNumberModelTests(TestCase):
    def test_separators_are_removed_on_save(self):
        phone = PhoneNumber.objects.create(dsl_service=make_service(phones=()), number="042-111 222")
        self.assertEqual(phone.number, "042111222")

    def test_normalize_phone(self):
        self.assertEqual(normalize_phone("+92 (42) 111-222"), "+9242111222")

    def test_phone_unique_across_services(self):
        make_service(phones=("0421111111",))
        other = make_service(customer=make_customer(name="Other"), phones=())
        with self.assertRaises(IntegrityError), transaction.atomic():
            PhoneNumber.objects.create(dsl_service=other, number="0421111111")

    def test_customer_name_unique_within_office(self):
        office = make_office()
        Customer.objects.create(office=office, name="Accounts")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Customer.objects.create(office=office, name="Accounts")
        Customer.objects.create(office=make_office("Other office"), name="Accounts")


class DslServiceApiTests(TestCase):
    def setUp(self):
        self.engineer = client_for(make_user(Role.ENGINEER))
        self.customer = make_customer()

    def create(self, phones, client=None):
        return (client or self.engineer).post(
            "/api/dsl-services/",
            {"customer": self.customer.pk, "service_type": "internet", "phone_numbers": phones},
            format="json",
        )

    def test_create_service_with_phone_numbers(self):
        response = self.create(["042-1111111", "0421111112"])
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["phone_numbers"], ["0421111111", "0421111112"])

    def test_service_stores_advice_note_details(self):
        response = self.engineer.post(
            "/api/dsl-services/",
            {
                "customer": self.customer.pk, "service_type": "gpon", "bandwidth_mbps": 10,
                "package": "Gold", "msag_location": "MSAG-1", "slot_port": "2/4", "file_no": "F-1",
                "activation_date": "2026-01-15", "phone_numbers": [],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["service_type_display"], "GPON")
        self.assertEqual(response.data["bandwidth_mbps"], 10)
        self.assertEqual(response.data["slot_port"], "2/4")

    def test_duplicate_phone_is_rejected_with_clear_message(self):
        make_service(customer=self.customer, phones=("0421111111",))
        response = self.create(["042 1111111"])
        self.assertEqual(response.status_code, 400)
        self.assertIn("already assigned to DSL service", str(response.data["phone_numbers"]))

    def test_duplicate_within_request_is_rejected(self):
        response = self.create(["0421111111", "042-1111111"])
        self.assertEqual(response.status_code, 400)
        self.assertIn("more than once", str(response.data["phone_numbers"]))

    def test_invalid_phone_is_rejected(self):
        response = self.create(["abc"])
        self.assertEqual(response.status_code, 400)
        self.assertIn("valid phone number", str(response.data["phone_numbers"]))

    def test_service_can_keep_its_own_numbers_on_update(self):
        service = make_service(customer=self.customer, phones=("0421111111",))
        response = self.engineer.patch(
            f"/api/dsl-services/{service.pk}/",
            {"phone_numbers": ["0421111111", "0421111119"]},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(service.phone_list, ["0421111111", "0421111119"])

    def test_update_cannot_take_another_services_number(self):
        make_service(customer=self.customer, phones=("0421111111",))
        other = make_service(customer=self.customer, phones=("0421111112",))
        response = self.engineer.patch(
            f"/api/dsl-services/{other.pk}/", {"phone_numbers": ["0421111111"]}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_filter_by_phone_and_office(self):
        make_service(customer=self.customer, phones=("0421111111",))
        make_service(customer=make_customer(make_office("Elsewhere"), "Other"), phones=("0559999999",))
        by_phone = self.engineer.get("/api/dsl-services/", {"phone": "0421"})
        self.assertEqual(by_phone.data["count"], 1)
        by_office = self.engineer.get("/api/dsl-services/", {"office": "Elsewhere"})
        self.assertEqual(by_office.data["count"], 1)


class CustomerPermissionTests(TestCase):
    def test_roles_that_may_write_customers(self):
        payload = {"name": "New office", "category": "government"}
        for role, expected in (
            (Role.ADMIN, 201), (Role.ENGINEER, 201), (Role.STORE_KEEPER, 403),
            (Role.ACCOUNTS, 403), (Role.AUDITOR, 403),
        ):
            response = client_for(make_user(role)).post("/api/offices/", dict(payload, name=role), format="json")
            self.assertEqual(response.status_code, expected, role)

    def test_everyone_signed_in_can_read(self):
        make_office()
        for role in Role.values:
            self.assertEqual(client_for(make_user(role)).get("/api/offices/").status_code, 200, role)

    def test_anonymous_is_rejected(self):
        for path in ("/api/offices/", "/api/customers/", "/api/dsl-services/"):
            self.assertEqual(client_for().get(path).status_code, 401, path)

    def test_duplicate_office_name_message(self):
        make_office("Same")
        response = client_for(make_user(Role.ADMIN)).post(
            "/api/offices/", {"name": "Same", "category": "government"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("already exists", str(response.data["name"]))

    def test_office_with_customers_cannot_be_deleted(self):
        customer = make_customer()
        response = client_for(make_user(Role.ADMIN)).delete(f"/api/offices/{customer.office_id}/")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(DslService.objects.count(), 0)
