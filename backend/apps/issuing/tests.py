import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.accounts.models import Role
from apps.core.testing import client_for, make_customer, make_modem, make_office, make_service, make_user
from apps.customers.models import Customer, DslService, Office, PhoneNumber
from apps.inventory.models import Modem, StockMovement
from apps.issuing import services
from apps.issuing.models import Issue

Status = Modem.Status


class IssueWorkflowTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client = client_for(self.user)
        self.service = make_service(phones=("0421111111",))

    def issue(self, modem, service=None, client=None):
        return (client or self.client).post(
            "/api/issues/",
            {"modem": modem.pk, "dsl_service": (service or self.service).pk},
            format="json",
        )

    def test_new_installation_links_customer_line_and_logs_movement(self):
        modem = make_modem()
        response = self.issue(modem)
        self.assertEqual(response.status_code, 201)
        issue = Issue.objects.get()
        self.assertEqual(issue.issue_type, "new_installation")
        self.assertEqual(issue.customer, self.service.customer)
        self.assertEqual(issue.dsl_service, self.service)
        modem.refresh_from_db()
        self.assertEqual(modem.status, Status.ISSUED)
        movement = StockMovement.objects.get(modem=modem, movement_type="issue")
        self.assertEqual(movement.performed_by, self.user)
        self.assertEqual(movement.customer, self.service.customer)
        self.assertEqual(response.data["phone_numbers"], ["0421111111"])

    def test_only_in_stock_modems_can_be_issued(self):
        for index, status in enumerate((Status.UNDER_REPAIR, Status.FAULTY, Status.ISSUED, Status.RETIRED)):
            modem = make_modem(f"BAD{index}000", status)
            response = self.issue(modem)
            self.assertEqual(response.status_code, 400, status)
            self.assertIn("Only modems in stock can be issued", str(response.data["modem"]))
        self.assertEqual(Issue.objects.count(), 0)

    def test_line_with_modem_needs_replacement_not_new_installation(self):
        self.issue(make_modem("AAA1111"))
        response = self.issue(make_modem("BBB2222"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("AAA1111", str(response.data["dsl_service"]))

    def test_disconnected_line_cannot_receive_modem(self):
        self.service.status = "disconnected"
        self.service.save()
        self.assertEqual(self.issue(make_modem()).status_code, 400)

    def test_roles_that_may_issue(self):
        for role, expected in (
            (Role.STORE_KEEPER, 201), (Role.ADMIN, 201), (Role.ENGINEER, 403),
            (Role.ACCOUNTS, 403), (Role.AUDITOR, 403),
        ):
            service = make_service(customer=make_customer(make_office(f"O-{role}")), phones=())
            modem = make_modem(f"ROLE-{role}")
            response = self.issue(modem, service, client_for(make_user(role)))
            self.assertEqual(response.status_code, expected, role)


class ReplacementWorkflowTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client = client_for(self.user)
        self.service = make_service()
        self.faulty = make_modem("OLD0001")
        self.old_issue = services.issue_new_modem(modem=self.faulty, dsl_service=self.service, user=self.user)
        self.new = make_modem("NEW0001")

    def replace(self, replacement=None, issue=None, client=None):
        return (client or self.client).post(
            "/api/issues/replace/",
            {
                "issue": (issue or self.old_issue).pk,
                "replacement_modem": (replacement or self.new).pk,
                "notes": "No sync",
            },
            format="json",
        )

    def test_replacement_returns_faulty_modem_and_issues_new_one(self):
        response = self.replace()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["issue_type"], "replacement")
        self.assertEqual(response.data["replaces_serial"], "OLD0001")
        self.old_issue.refresh_from_db()
        self.assertFalse(self.old_issue.is_active)
        self.assertEqual(self.old_issue.return_condition, "faulty")
        self.assertEqual(self.old_issue.received_by, self.user)
        self.faulty.refresh_from_db()
        self.new.refresh_from_db()
        self.assertEqual(self.faulty.status, Status.FAULTY)
        self.assertEqual(self.new.status, Status.ISSUED)

    def test_replacement_links_both_issues_on_the_same_line(self):
        self.replace()
        new_issue = Issue.objects.get(issue_type="replacement")
        self.assertEqual(new_issue.replaces, self.old_issue)
        self.assertEqual(self.old_issue.replaced_by, new_issue)
        self.assertEqual(new_issue.dsl_service, self.service)
        self.assertEqual(new_issue.customer, self.service.customer)

    def test_both_modems_keep_full_history(self):
        self.replace()
        old_types = list(self.faulty.movements.order_by("id").values_list("movement_type", flat=True))
        new_types = list(self.new.movements.order_by("id").values_list("movement_type", flat=True))
        self.assertEqual(old_types, ["issue", "return"])
        self.assertEqual(new_types, ["issue"])
        return_movement = self.faulty.movements.get(movement_type="return")
        self.assertEqual((return_movement.from_status, return_movement.to_status), ("issued", "faulty"))
        history = self.client.get(f"/api/modems/{self.faulty.pk}/history/").data["movements"]
        self.assertEqual([m["movement_type"] for m in history], ["return", "issue"])

    def test_replacement_modem_must_be_in_stock(self):
        for index, status in enumerate((Status.UNDER_REPAIR, Status.FAULTY, Status.RETIRED)):
            response = self.replace(make_modem(f"BAD{index}000", status))
            self.assertEqual(response.status_code, 400, status)
            self.assertIn("Only modems in stock", str(response.data["replacement_modem"]))
        self.old_issue.refresh_from_db()
        self.assertTrue(self.old_issue.is_active)
        self.faulty.refresh_from_db()
        self.assertEqual(self.faulty.status, Status.ISSUED)

    def test_failed_replacement_changes_nothing(self):
        bad = make_modem("BAD0001", Status.UNDER_REPAIR)
        before = StockMovement.objects.count()
        self.replace(bad)
        self.assertEqual(StockMovement.objects.count(), before)
        self.assertEqual(Issue.objects.count(), 1)

    def test_cannot_replace_an_already_returned_modem(self):
        self.replace()
        response = self.replace(make_modem("NEW0002"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("already returned", str(response.data["issue"]))

    def test_replacement_must_differ_from_faulty_modem(self):
        self.assertEqual(self.replace(self.faulty).status_code, 400)

    def test_only_issuing_roles_can_replace(self):
        for role in (Role.ENGINEER, Role.ACCOUNTS, Role.AUDITOR):
            self.assertEqual(self.replace(client=client_for(make_user(role))).status_code, 403, role)
        self.assertEqual(self.replace(client=client_for(make_user(Role.ADMIN))).status_code, 201)

    def test_line_shows_current_modem(self):
        self.replace()
        response = self.client.get(f"/api/dsl-services/{self.service.pk}/")
        self.assertEqual(response.data["active_issue"]["serial_number"], "NEW0001")


class ReturnTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client = client_for(self.user)
        self.modem = make_modem()
        self.issue = services.issue_new_modem(modem=self.modem, dsl_service=make_service(), user=self.user)

    def test_good_return_puts_modem_back_in_stock(self):
        response = self.client.post(f"/api/issues/{self.issue.pk}/return/", {"condition": "good"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.modem.refresh_from_db()
        self.assertEqual(self.modem.status, Status.IN_STOCK)
        self.assertEqual(Modem.objects.available_for_issue().count(), 1)

    def test_faulty_return_marks_modem_faulty(self):
        self.client.post(f"/api/issues/{self.issue.pk}/return/", {"condition": "faulty"}, format="json")
        self.modem.refresh_from_db()
        self.assertEqual(self.modem.status, Status.FAULTY)
        self.assertEqual(Modem.objects.available_for_issue().count(), 0)

    def test_second_return_is_rejected(self):
        self.client.post(f"/api/issues/{self.issue.pk}/return/", {"condition": "good"}, format="json")
        response = self.client.post(f"/api/issues/{self.issue.pk}/return/", {"condition": "good"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_return_needs_issuing_role(self):
        auditor = client_for(make_user(Role.AUDITOR))
        response = auditor.post(f"/api/issues/{self.issue.pk}/return/", {"condition": "good"}, format="json")
        self.assertEqual(response.status_code, 403)


class SearchAndReportTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client = client_for(self.user)
        self.a = make_service(customer=make_customer(make_office("Office A"), "Cust A"), phones=("0421111111",))
        self.b = make_service(customer=make_customer(make_office("Office B"), "Cust B"), phones=("0422222222",))
        services.issue_new_modem(modem=make_modem("AAA1111"), dsl_service=self.a, user=self.user)
        issue_b = services.issue_new_modem(modem=make_modem("BBB2222"), dsl_service=self.b, user=self.user)
        services.replace_faulty_modem(issue=issue_b, replacement_modem=make_modem("BBB3333"), user=self.user)

    def test_filter_issues_by_phone_customer_office_serial_type(self):
        def get(**params):
            return self.client.get("/api/issues/", params).data["count"]

        self.assertEqual(get(phone="0421"), 1)
        self.assertEqual(get(customer="Cust B"), 2)
        self.assertEqual(get(office="Office A"), 1)
        self.assertEqual(get(serial="bbb"), 2)
        self.assertEqual(get(issue_type="replacement"), 1)
        self.assertEqual(get(state="active"), 2)
        self.assertEqual(get(state="returned"), 1)
        self.assertEqual(get(date_from="2000-01-01", date_to="2100-01-01"), 3)
        self.assertEqual(get(date_to="2000-01-01"), 0)

    def test_filter_modems_by_phone_customer_office(self):
        def get(**params):
            return self.client.get("/api/modems/", params).data["count"]

        self.assertEqual(get(phone="0422222222"), 2)
        self.assertEqual(get(customer="Cust A"), 1)
        self.assertEqual(get(office="Office B"), 2)

    def test_report_totals_and_grouping(self):
        data = self.client.get("/api/reports/activity/").data
        self.assertEqual(data["totals"], {"new_installations": 2, "replacements": 1, "faulty_returns": 1})
        self.assertEqual(len(data["by_period"]), 1)
        by_customer = {row["customer"]: row for row in data["by_customer"]}
        self.assertEqual(by_customer["Cust A"]["new_installations"], 1)
        self.assertEqual(by_customer["Cust B"]["replacements"], 1)
        self.assertEqual(by_customer["Cust B"]["faulty_returns"], 1)

    def test_report_filters_by_customer_and_period(self):
        data = self.client.get("/api/reports/activity/", {"customer": "Cust A"}).data
        self.assertEqual(data["totals"], {"new_installations": 1, "replacements": 0, "faulty_returns": 0})
        empty = self.client.get("/api/reports/activity/", {"date_to": "2000-01-01"}).data
        self.assertEqual(empty["totals"], {"new_installations": 0, "replacements": 0, "faulty_returns": 0})

    def test_issues_export(self):
        body = self.client.get("/api/issues/export/", {"customer": "Cust B"}).content.decode("utf-8-sig")
        self.assertIn("BBB3333", body)
        self.assertNotIn("AAA1111", body)


class ReceiptTests(TestCase):
    PDF = b"%PDF-1.4 signed receipt"

    def setUp(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)
        self.user = make_user()
        self.client = client_for(self.user)
        self.issue = services.issue_new_modem(
            modem=make_modem(), dsl_service=make_service(), user=self.user
        )
        self.url = f"/api/issues/{self.issue.pk}/receipt/"

    def upload(self, name="receipt.pdf", content=None, client=None):
        file = SimpleUploadedFile(name, content or self.PDF)
        return (client or self.client).post(self.url, {"receipt": file}, format="multipart")

    def test_new_issue_has_pending_receipt(self):
        data = self.client.get(f"/api/issues/{self.issue.pk}/").data
        self.assertEqual(data["receipt_status"], "pending")

    def test_attach_receipt_marks_it_attached_and_records_uploader(self):
        response = self.upload()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["receipt_status"], "attached")
        self.assertEqual(response.data["receipt_uploaded_by"], self.user.username)
        self.assertIsNotNone(response.data["receipt_uploaded_at"])

    def test_receipt_can_be_viewed(self):
        self.upload()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(b"".join(response.streaming_content), self.PDF)

    def test_viewing_without_receipt_is_404(self):
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_rejects_wrong_type_fake_content_and_large_files(self):
        self.assertEqual(self.upload("receipt.exe").status_code, 400)
        fake = self.upload("receipt.pdf", b"not really a pdf")
        self.assertEqual(fake.status_code, 400)
        self.assertIn("does not match", str(fake.data["receipt"]))
        big = self.upload("receipt.pdf", b"%PDF" + b"0" * (5 * 1024 * 1024))
        self.assertIn("5 MB", str(big.data["receipt"]))
        self.assertEqual(self.client.get(f"/api/issues/{self.issue.pk}/").data["receipt_status"], "pending")

    def test_only_administrator_can_replace_a_receipt(self):
        self.upload()
        self.assertEqual(self.upload().status_code, 400)
        admin = client_for(make_user(Role.ADMIN))
        self.assertEqual(self.upload(content=b"%PDF-1.4 second", client=admin).status_code, 200)

    def test_roles_that_may_attach_but_all_may_view(self):
        for role in (Role.ENGINEER, Role.AUDITOR):
            self.assertEqual(self.upload(client=client_for(make_user(role))).status_code, 403, role)
        self.upload()
        for role in (Role.ENGINEER, Role.AUDITOR):
            self.assertEqual(client_for(make_user(role)).get(self.url).status_code, 200, role)
        self.assertEqual(client_for().get(self.url).status_code, 401)

    def test_filter_and_summary_count_pending_receipts(self):
        other = services.issue_new_modem(
            modem=make_modem("OTHER01"),
            dsl_service=make_service(make_customer(make_office("Office B"), "B"), ("0429999999",)),
            user=self.user,
        )
        self.upload()
        self.assertEqual(self.client.get("/api/issues/", {"receipt": "attached"}).data["count"], 1)
        pending = self.client.get("/api/issues/", {"receipt": "pending"}).data
        self.assertEqual([i["id"] for i in pending["results"]], [other.pk])
        self.assertEqual(self.client.get("/api/stock/summary/").data["pending_receipts"], 1)


class DeliveryNoteAndSearchTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client = client_for(self.user)
        self.service = make_service(phones=("0421234567",))
        self.issue = services.issue_new_modem(
            modem=make_modem("NOTE0001"), dsl_service=self.service, user=self.user
        )

    def test_advice_note_shows_customer_line_and_modem(self):
        response = self.client.get(f"/api/issues/{self.issue.pk}/delivery-note/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"].split(";")[0], "text/html")
        body = response.content.decode()
        for expected in ("NOTE0001", "Revenue Section", "0421234567", f"NTC-{self.issue.pk:06d}"):
            self.assertIn(expected, body)

    def test_delivery_note_needs_sign_in_but_any_role_can_read(self):
        url = f"/api/issues/{self.issue.pk}/delivery-note/"
        self.assertEqual(client_for().get(url).status_code, 401)
        self.assertEqual(client_for(make_user(Role.AUDITOR)).get(url).status_code, 200)

    def test_global_search_finds_modems_and_lines(self):
        data = self.client.get("/api/search/", {"q": "note00"}).data
        self.assertEqual([m["serial_number"] for m in data["modems"]], ["NOTE0001"])
        by_phone = self.client.get("/api/search/", {"q": "042-1234"}).data
        self.assertEqual(by_phone["services"][0]["phone_numbers"], ["0421234567"])
        by_name = self.client.get("/api/search/", {"q": "revenue"}).data
        self.assertEqual(len(by_name["services"]), 1)

    def test_global_search_ignores_short_terms_and_anonymous(self):
        self.assertEqual(self.client.get("/api/search/", {"q": "n"}).data, {"modems": [], "services": []})
        self.assertEqual(client_for().get("/api/search/", {"q": "note"}).status_code, 401)


class AdviceNoteFieldsTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client = client_for(self.user)
        office = Office.objects.create(name="Collectorate", code="LHR-12", category="government", address="Mall Road")
        customer = Customer.objects.create(
            office=office, name="Revenue Section", contact_person="Ali Raza",
            designation="Assistant Director", bps="17",
        )
        self.service = DslService.objects.create(
            customer=customer, service_type="internet", bandwidth_mbps=4, package="Gold",
            msag_location="MSAG-12", slot_port="3/12", file_no="F-77/2026",
        )
        PhoneNumber.objects.create(dsl_service=self.service, number="0421234567")

    def note(self, issue):
        response = self.client.get(f"/api/issues/{issue.pk}/delivery-note/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_new_installation_fills_every_form_field(self):
        issue = services.issue_new_modem(
            modem=make_modem("FORM0001", model_name="D-Link DSL-2750U"),
            dsl_service=self.service, user=self.user, accessories=["power_adapter", "lan_cable"],
        )
        body = self.note(issue)
        for expected in (
            "Ali Raza", "Assistant Director", "17", "0421234567", "Collectorate", "FORM0001",
            "D-Link DSL-2750U", "LHR-12", "MSAG-12", "3/12", "Gold", "F-77/2026",
            "\u2611</span> New", "\u2610</span> Replacement", "\u2611</span> DSL", "\u2610</span> GPON",
            "\u2611</span> Power Adapter", "\u2611</span> LAN Cable",
            "\u2610</span> Line Cord", "\u2610</span> Splitter",
        ):
            self.assertIn(expected, body)

    def test_replacement_is_ticked_and_names_the_faulty_modem(self):
        old = services.issue_new_modem(modem=make_modem("OLD00001"), dsl_service=self.service, user=self.user)
        new = services.replace_faulty_modem(issue=old, replacement_modem=make_modem("NEW00001"), user=self.user)
        body = self.note(new)
        self.assertIn("\u2611</span> Replacement", body)
        self.assertIn("Replaces faulty modem OLD00001", body)

    def test_accessories_are_saved_through_the_api(self):
        response = self.client.post(
            "/api/issues/",
            {"modem": make_modem("API00001").pk, "dsl_service": self.service.pk, "accessories": ["splitter"]},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["accessories"], ["splitter"])
        bad = self.client.post(
            "/api/issues/",
            {"modem": make_modem("API00002").pk, "dsl_service": make_service().pk, "accessories": ["laptop"]},
            format="json",
        )
        self.assertEqual(bad.status_code, 400)
