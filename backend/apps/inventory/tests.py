import io

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

from apps.accounts.models import Role
from apps.core.exceptions import DomainError
from apps.core.testing import client_for, make_modem, make_user
from apps.inventory import services
from apps.inventory.models import ImmutableRecordError, Modem, StockMovement

Status = Modem.Status


class ModemModelTests(TestCase):
    def test_serial_is_trimmed_and_uppercased(self):
        modem = Modem.objects.create(serial_number="  ab-1234 ", model_name="X")
        self.assertEqual(modem.serial_number, "AB-1234")

    def test_serial_unique_at_database_level(self):
        make_modem("SN0001")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Modem.objects.create(serial_number="sn0001", model_name="X")

    def test_invalid_serial_fails_validation(self):
        for bad in ("AB", "AB 12 34", "AB#1234"):
            with self.assertRaises(ValidationError, msg=bad):
                Modem(serial_number=bad, model_name="X", received_at="2026-01-01").full_clean()

    def test_available_for_issue_is_in_stock_only(self):
        for index, status in enumerate(Status.values):
            make_modem(f"SN100{index}", status)
        available = Modem.objects.available_for_issue()
        self.assertEqual({m.status for m in available}, {Status.IN_STOCK})
        self.assertFalse(available.filter(status=Status.UNDER_REPAIR).exists())


class MovementLogTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.modem = services.receive_modem(serial_number="SN0001", model_name="X", user=self.user)
        self.movement = StockMovement.objects.get(modem=self.modem)

    def test_receipt_is_logged_with_user_and_time(self):
        self.assertEqual(self.movement.movement_type, "receipt")
        self.assertEqual(self.movement.performed_by, self.user)
        self.assertIsNotNone(self.movement.timestamp)

    def test_movement_cannot_be_edited_or_deleted(self):
        self.movement.note = "changed"
        with self.assertRaises(ImmutableRecordError):
            self.movement.save()
        with self.assertRaises(ImmutableRecordError):
            self.movement.delete()
        with self.assertRaises(ImmutableRecordError):
            StockMovement.objects.update(note="changed")
        with self.assertRaises(ImmutableRecordError):
            StockMovement.objects.all().delete()

    def test_status_change_is_logged(self):
        services.change_status(modem=self.modem, new_status=Status.UNDER_REPAIR, user=self.user, note="Port dead")
        last = StockMovement.objects.filter(modem=self.modem).first()
        self.assertEqual((last.from_status, last.to_status), ("in_stock", "under_repair"))
        self.assertEqual(last.note, "Port dead")

    def test_invalid_transition_is_rejected(self):
        services.change_status(modem=self.modem, new_status=Status.RETIRED, user=self.user)
        with self.assertRaises(DomainError):
            services.change_status(modem=self.modem, new_status=Status.IN_STOCK, user=self.user)

    def test_issued_modem_cannot_change_status_manually(self):
        modem = make_modem("SN0002", Status.ISSUED)
        with self.assertRaises(DomainError) as ctx:
            services.change_status(modem=modem, new_status=Status.FAULTY, user=self.user)
        self.assertIn("Record its return", ctx.exception.message)


class ModemApiTests(TestCase):
    def setUp(self):
        self.keeper = client_for(make_user(Role.STORE_KEEPER))

    def test_receive_modem(self):
        response = self.keeper.post(
            "/api/modems/", {"serial_number": "zx-9001", "model_name": "ZXV10"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["serial_number"], "ZX-9001")
        self.assertEqual(response.data["status"], "in_stock")
        self.assertEqual(StockMovement.objects.filter(modem_id=response.data["id"]).count(), 1)

    def test_status_cannot_be_set_on_create(self):
        response = self.keeper.post(
            "/api/modems/", {"serial_number": "ZX-9002", "model_name": "M", "status": "retired"}, format="json"
        )
        self.assertEqual(response.data["status"], "in_stock")

    def test_duplicate_serial_message(self):
        make_modem("SN0001")
        response = self.keeper.post("/api/modems/", {"serial_number": "sn0001", "model_name": "M"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("already exists", str(response.data["serial_number"]))

    def test_invalid_serial_message(self):
        response = self.keeper.post("/api/modems/", {"serial_number": "x", "model_name": "M"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("4 to 64 characters", str(response.data["serial_number"]))

    def test_available_excludes_everything_but_in_stock(self):
        make_modem("SN0001", Status.IN_STOCK)
        make_modem("SN0002", Status.UNDER_REPAIR)
        make_modem("SN0003", Status.FAULTY)
        make_modem("SN0004", Status.ISSUED)
        response = self.keeper.get("/api/modems/available/")
        self.assertEqual([m["serial_number"] for m in response.data["results"]], ["SN0001"])

    def test_available_ignores_status_filter_for_under_repair(self):
        make_modem("SN0002", Status.UNDER_REPAIR)
        response = self.keeper.get("/api/modems/available/", {"status": "under_repair"})
        self.assertEqual(response.data["count"], 0)

    def test_full_list_still_shows_under_repair_modems(self):
        make_modem("SN0002", Status.UNDER_REPAIR)
        response = self.keeper.get("/api/modems/", {"status": "under_repair"})
        self.assertEqual(response.data["count"], 1)

    def test_roles_and_modem_writes(self):
        payload = {"serial_number": "SN7000", "model_name": "M"}
        for role, expected in (
            (Role.ADMIN, 201), (Role.STORE_KEEPER, 201), (Role.ENGINEER, 403),
            (Role.ACCOUNTS, 403), (Role.AUDITOR, 403),
        ):
            payload["serial_number"] = f"SN-{role}-1"
            response = client_for(make_user(role)).post("/api/modems/", payload, format="json")
            self.assertEqual(response.status_code, expected, role)

    def test_anonymous_is_rejected_everywhere(self):
        for path in ("/api/modems/", "/api/modems/available/", "/api/movements/", "/api/stock/summary/",
                     "/api/issues/", "/api/reports/activity/", "/api/modems/export/"):
            self.assertEqual(client_for().get(path).status_code, 401, path)

    def test_auditor_can_read_but_not_change_status(self):
        modem = make_modem()
        auditor = client_for(make_user(Role.AUDITOR))
        self.assertEqual(auditor.get(f"/api/modems/{modem.pk}/").status_code, 200)
        response = auditor.post(f"/api/modems/{modem.pk}/change-status/", {"status": "faulty"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_engineer_can_change_status(self):
        modem = make_modem()
        engineer = client_for(make_user(Role.ENGINEER))
        response = engineer.post(
            f"/api/modems/{modem.pk}/change-status/", {"status": "under_repair"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "under_repair")

    def test_cannot_set_status_to_issued_manually(self):
        modem = make_modem()
        response = self.keeper.post(f"/api/modems/{modem.pk}/change-status/", {"status": "issued"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_movement_log_is_read_only_through_api(self):
        user = make_user(Role.ADMIN)
        modem = services.receive_modem(serial_number="SN0001", model_name="X", user=user)
        movement = StockMovement.objects.get(modem=modem)
        admin = client_for(user)
        self.assertEqual(admin.get("/api/movements/").status_code, 200)
        self.assertEqual(admin.patch(f"/api/movements/{movement.pk}/", {"note": "x"}, format="json").status_code, 403)
        self.assertEqual(admin.delete(f"/api/movements/{movement.pk}/").status_code, 403)

    def test_history_lists_every_movement(self):
        user = make_user()
        modem = services.receive_modem(serial_number="SN0001", model_name="X", user=user)
        services.change_status(modem=modem, new_status=Status.UNDER_REPAIR, user=user)
        services.change_status(modem=modem, new_status=Status.IN_STOCK, user=user)
        response = self.keeper.get(f"/api/modems/{modem.pk}/history/")
        self.assertEqual(len(response.data["movements"]), 3)

    def test_filter_by_serial_and_date_range(self):
        user = make_user()
        services.receive_modem(serial_number="AAA111", model_name="X", user=user)
        services.receive_modem(serial_number="BBB222", model_name="X", user=user)
        self.assertEqual(self.keeper.get("/api/modems/", {"serial": "aaa"}).data["count"], 1)
        self.assertEqual(self.keeper.get("/api/movements/", {"date_from": "2000-01-01"}).data["count"], 2)
        self.assertEqual(self.keeper.get("/api/movements/", {"date_to": "2000-01-01"}).data["count"], 0)

    @override_settings(LOW_STOCK_THRESHOLD=2)
    def test_stock_summary_flags_low_stock(self):
        for index in range(3):
            make_modem(f"AAA{index}001", model_name="Plenty")
        make_modem("BBB0001", model_name="Scarce")
        make_modem("BBB0002", Status.ISSUED, model_name="Scarce")
        data = self.keeper.get("/api/stock/summary/").data
        flags = {row["model_name"]: row["low_stock"] for row in data["by_model"]}
        self.assertEqual(flags, {"Plenty": False, "Scarce": True})
        self.assertEqual(data["totals"]["in_stock"], 4)
        self.assertEqual(data["totals"]["issued"], 1)


class CsvTests(TestCase):
    def setUp(self):
        self.keeper = client_for(make_user(Role.STORE_KEEPER))

    def upload(self, text, client=None):
        file = SimpleUploadedFile("stock.csv", text.encode("utf-8"), content_type="text/csv")
        return (client or self.keeper).post("/api/modems/import/", {"file": file}, format="multipart")

    def test_import_creates_modems_and_receipts(self):
        response = self.upload("serial_number,model_name,received_at,notes\nAAA1111,ZXV10,2026-01-05,box 1\nBBB2222,ZXV10,,\n")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["imported"], 2)
        self.assertEqual(StockMovement.objects.filter(movement_type="receipt").count(), 2)

    def test_import_is_all_or_nothing(self):
        make_modem("AAA1111")
        response = self.upload("serial_number,model_name\nCCC3333,X\nAAA1111,X\nCCC3333,X\n,X\n")
        self.assertEqual(response.status_code, 400)
        self.assertEqual({e["row"] for e in response.data["errors"]}, {3, 4, 5})
        self.assertFalse(Modem.objects.filter(serial_number="CCC3333").exists())

    def test_import_requires_columns(self):
        response = self.upload("serial,model\nAAA1111,X\n")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Missing column", str(response.data["file"]))

    def test_import_needs_inventory_write_role(self):
        auditor = client_for(make_user(Role.AUDITOR))
        self.assertEqual(self.upload("serial_number,model_name\nAAA1111,X\n", auditor).status_code, 403)

    def test_export_applies_filters_and_neutralises_formulas(self):
        make_modem("AAA1111")
        Modem.objects.create(serial_number="BBB2222", model_name="=SUM(A1)")
        response = self.keeper.get("/api/modems/export/", {"serial": "BBB"})
        body = response.content.decode("utf-8-sig")
        self.assertIn("BBB2222", body)
        self.assertNotIn("AAA1111", body)
        self.assertIn("'=SUM(A1)", body)
        self.assertEqual(response["Content-Type"].split(";")[0], "text/csv")

    def test_movement_export(self):
        services.receive_modem(serial_number="AAA1111", model_name="X", user=make_user())
        body = self.keeper.get("/api/movements/export/").content.decode("utf-8-sig")
        self.assertIn("AAA1111", body)
        self.assertIn("receipt", io.StringIO(body).read())


class OrderingTests(TestCase):
    def test_modems_can_be_sorted_both_ways(self):
        for serial in ("BBB2222", "AAA1111", "CCC3333"):
            make_modem(serial)
        client = client_for(make_user())
        up = [m["serial_number"] for m in client.get("/api/modems/", {"ordering": "serial_number"}).data["results"]]
        down = [m["serial_number"] for m in client.get("/api/modems/", {"ordering": "-serial_number"}).data["results"]]
        self.assertEqual(up, ["AAA1111", "BBB2222", "CCC3333"])
        self.assertEqual(down, list(reversed(up)))
