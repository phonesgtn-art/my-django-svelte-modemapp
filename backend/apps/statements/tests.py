from datetime import datetime, time, timedelta
from decimal import Decimal

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import Role
from apps.core.testing import client_for, make_service, make_user
from apps.inventory import services as stock
from apps.inventory.models import ImmutableRecordError, Modem, StockMovement
from apps.issuing import services as issuing

from . import periods, services
from .models import StockStatement


def today():
    return timezone.localdate()


def this_month():
    return periods.month_bounds(today().year, today().month)


def last_month():
    first, _ = this_month()
    return periods.month_bounds((first - timedelta(days=1)).year, (first - timedelta(days=1)).month)


class PeriodTests(SimpleTestCase):
    def test_fiscal_year_runs_july_to_june(self):
        start, end = periods.fiscal_year_bounds(2025, 7)
        self.assertEqual((start.isoformat(), end.isoformat()), ("2025-07-01", "2026-06-30"))
        self.assertEqual(periods.fiscal_year_label(2025, 7), "2025-26")

    def test_calendar_year_when_start_month_is_january(self):
        start, end = periods.fiscal_year_bounds(2026, 1)
        self.assertEqual((start.isoformat(), end.isoformat()), ("2026-01-01", "2026-12-31"))
        self.assertEqual(periods.fiscal_year_label(2026, 1), "2026")

    def test_months_in_a_fiscal_year(self):
        start, end = periods.fiscal_year_bounds(2025, 7)
        self.assertEqual(len(list(periods.months_in_range(start, end))), 12)

    def test_leap_february(self):
        self.assertEqual(periods.month_bounds(2024, 2)[1].day, 29)

    def test_age_buckets(self):
        self.assertEqual(periods.age_bucket(30), "0 to 30 days")
        self.assertEqual(periods.age_bucket(31), "31 to 90 days")
        self.assertEqual(periods.age_bucket(366), "Over 365 days")


class StatementFigureTests(TestCase):
    def setUp(self):
        self.user = make_user(Role.STORE_KEEPER)
        for serial, model, cost in (("AAA1111", "ZXV10", "100.00"), ("BBB2222", "ZXV10", "200.00"), ("CCC3333", "HG8245", "300.00")):
            stock.receive_modem(serial_number=serial, model_name=model, user=self.user, unit_cost=Decimal(cost))
        self.start, self.end = this_month()

    def build(self, end=None):
        return services.build_statement("month", self.start, end or self.end, "Test")

    def row(self, data, key):
        return next(r for r in data["roll_forward"] if r["key"] == key)

    def test_receipts_are_valued_and_reconciled(self):
        data = self.build()
        in_stock = self.row(data, "in_stock")
        self.assertEqual(in_stock["opening"], {"qty": 0, "value": "0.00"})
        self.assertEqual(in_stock["receipts"], {"qty": 3, "value": "600.00"})
        self.assertEqual(in_stock["closing"], {"qty": 3, "value": "600.00"})
        self.assertEqual(data["held_total"]["closing"], {"qty": 3, "value": "600.00"})
        self.assertTrue(data["controls"]["reconciliation_ok"])
        self.assertEqual(data["summary"]["in_stock_value"], "600.00")

    def test_issue_return_and_retirement_flow_through_the_roll_forward(self):
        modem = Modem.objects.get(serial_number="AAA1111")
        issue = issuing.issue_new_modem(modem=modem, dsl_service=make_service(), user=self.user)
        issuing.return_modem(issue=issue, condition="faulty", user=self.user)
        stock.change_status(modem=modem, new_status="retired", user=self.user, note="Beyond repair")
        data = self.build()
        labels = {m["label"]: m for m in data["movements"]}
        self.assertEqual(labels["Issued to customers"]["qty"], 1)
        self.assertEqual(labels["Issued to customers"]["value"], "100.00")
        self.assertEqual(labels["Returned faulty"]["qty"], 1)
        self.assertEqual(self.row(data, "in_stock")["closing"], {"qty": 2, "value": "500.00"})
        self.assertEqual(self.row(data, "retired")["closing"], {"qty": 1, "value": "100.00"})
        self.assertEqual(data["held_total"]["retired"], {"qty": 1, "value": "100.00"})
        self.assertEqual(data["held_total"]["closing"], {"qty": 2, "value": "500.00"})
        self.assertTrue(data["controls"]["reconciliation_ok"])
        self.assertEqual(data["write_offs"][0]["serial"], "AAA1111")
        self.assertEqual(data["write_offs"][0]["cost"], "100.00")
        self.assertEqual(data["write_offs"][0]["note"], "Beyond repair")

    def test_units_without_cost_are_counted_but_not_valued(self):
        stock.receive_modem(serial_number="NOCOST1", model_name="ZXV10", user=self.user)
        data = self.build()
        self.assertEqual(data["controls"]["uncosted_units_closing"], 1)
        self.assertEqual(self.row(data, "in_stock")["closing"], {"qty": 4, "value": "600.00"})
        self.assertTrue(data["controls"]["reconciliation_ok"])

    def test_faulty_units_appear_in_the_impairment_review(self):
        modem = Modem.objects.get(serial_number="BBB2222")
        issue = issuing.issue_new_modem(modem=modem, dsl_service=make_service(), user=self.user)
        issuing.return_modem(issue=issue, condition="faulty", user=self.user)
        review = self.build()["impairment_review"]
        self.assertEqual([(r["serial"], r["status"], r["cost"]) for r in review], [("BBB2222", "faulty", "200.00")])

    def test_pending_receipts_are_counted_at_period_end(self):
        issuing.issue_new_modem(
            modem=Modem.objects.get(serial_number="CCC3333"), dsl_service=make_service(), user=self.user
        )
        self.assertEqual(self.build()["controls"]["pending_receipts_at_end"], 1)
        self.assertEqual(self.build()["activity"]["new_installations"], 1)

    def test_valuation_by_model(self):
        rows = {r["model_name"]: r for r in self.build()["valuation_by_model"]}
        self.assertEqual((rows["ZXV10"]["held_qty"], rows["ZXV10"]["held_value"]), (2, "300.00"))
        self.assertEqual((rows["HG8245"]["held_qty"], rows["HG8245"]["held_value"]), (1, "300.00"))

    def test_ageing_buckets_use_the_received_date(self):
        stock.receive_modem(
            serial_number="OLD0001", model_name="ZXV10", user=self.user,
            unit_cost=Decimal("80.00"), received_at=today() - timedelta(days=40),
        )
        ageing = {a["bucket"]: a for a in self.build(end=today())["ageing"]}
        self.assertEqual(ageing["31 to 90 days"], {"bucket": "31 to 90 days", "qty": 1, "value": "80.00"})
        self.assertEqual(ageing["0 to 30 days"]["qty"], 3)

    def test_balances_are_rebuilt_for_past_and_current_periods(self):
        prev_start, prev_end = last_month()
        when = timezone.make_aware(datetime.combine(prev_start + timedelta(days=5), time(10, 0)))
        modem = Modem.objects.create(serial_number="PAST0001", model_name="OLDMODEL", unit_cost=Decimal("50.00"))
        StockMovement.objects.create(
            modem=modem, movement_type="receipt", from_status="", to_status="in_stock",
            performed_by=self.user, timestamp=when,
        )
        StockMovement.objects.create(
            modem=modem, movement_type="issue", from_status="in_stock", to_status="issued", performed_by=self.user
        )
        Modem.objects.filter(pk=modem.pk).update(status="issued")

        previous = services.build_statement("month", prev_start, prev_end, "Last month")
        in_stock = self.row(previous, "in_stock")
        self.assertEqual(in_stock["opening"]["qty"], 0)
        self.assertEqual(in_stock["receipts"], {"qty": 1, "value": "50.00"})
        self.assertEqual(in_stock["closing"], {"qty": 1, "value": "50.00"})
        self.assertTrue(previous["controls"]["reconciliation_ok"])

        current = self.build()
        self.assertEqual(self.row(current, "in_stock")["opening"], {"qty": 1, "value": "50.00"})
        self.assertEqual(self.row(current, "issued")["closing"], {"qty": 1, "value": "50.00"})
        self.assertTrue(current["controls"]["reconciliation_ok"])

    @override_settings(FISCAL_YEAR_START_MONTH=7)
    def test_year_statement_has_a_row_for_each_month(self):
        start, end, label = services.period_for("year", periods.fiscal_year_of(today(), 7))
        data = services.build_statement("year", start, end, label)
        self.assertEqual(len(data["by_month"]), 12)
        self.assertTrue(label.startswith("FY "))
        self.assertTrue(data["controls"]["reconciliation_ok"])


@override_settings(ALLOW_SELF_APPROVAL=False, FISCAL_YEAR_START_MONTH=7)
class StatementApiTests(TestCase):
    def setUp(self):
        self.admin = make_user(Role.ADMIN, "boss")
        self.other_admin = make_user(Role.ADMIN, "boss2")
        self.accounts = make_user(Role.ACCOUNTS)
        self.keeper = make_user(Role.STORE_KEEPER)
        self.auditor = make_user(Role.AUDITOR)
        start, _ = last_month()
        self.payload = {"period_type": "month", "year": start.year, "month": start.month}

    def generate(self, user, payload=None):
        return client_for(user).post("/api/statements/generate/", payload or self.payload, format="json")

    def test_roles_that_may_prepare(self):
        self.assertEqual(self.generate(self.accounts).status_code, 201)
        self.assertEqual(self.generate(self.admin).status_code, 201)
        self.assertEqual(self.generate(self.keeper).status_code, 403)
        self.assertEqual(self.generate(self.auditor).status_code, 403)
        self.assertEqual(client_for().post("/api/statements/generate/", self.payload, format="json").status_code, 401)

    def test_everyone_signed_in_can_read(self):
        self.generate(self.accounts)
        for user in (self.keeper, self.auditor, self.accounts):
            response = client_for(user).get("/api/statements/")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["count"], 1)
        statement_id = StockStatement.objects.get().pk
        detail = client_for(self.auditor).get(f"/api/statements/{statement_id}/")
        self.assertIn("roll_forward", detail.data["data"])
        self.assertEqual(client_for().get("/api/statements/").status_code, 401)

    def test_preparing_again_refreshes_the_single_draft(self):
        self.generate(self.accounts)
        self.generate(self.admin)
        self.assertEqual(StockStatement.objects.count(), 1)
        self.assertEqual(StockStatement.objects.get().prepared_by, self.admin)

    def test_future_period_is_rejected(self):
        response = self.generate(self.accounts, {"period_type": "month", "year": today().year + 1, "month": 1})
        self.assertEqual(response.status_code, 400)

    def test_month_is_required_for_monthly_statements(self):
        response = self.generate(self.accounts, {"period_type": "month", "year": 2026})
        self.assertEqual(response.status_code, 400)

    def test_fiscal_year_statement(self):
        year = periods.fiscal_year_of(today(), 7) - 1
        response = self.generate(self.accounts, {"period_type": "year", "year": year})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["label"], f"FY {year}-{(year + 1) % 100:02d}")
        self.assertEqual(len(response.data["data"]["by_month"]), 12)

    def test_open_period_cannot_be_approved(self):
        current = {"period_type": "month", "year": today().year, "month": today().month}
        statement_id = self.generate(self.accounts, current).data["id"]
        response = client_for(self.admin).post(f"/api/statements/{statement_id}/approve/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("has not ended", str(response.data["detail"]))

    def test_preparer_cannot_approve_but_another_administrator_can(self):
        statement_id = self.generate(self.admin).data["id"]
        own = client_for(self.admin).post(f"/api/statements/{statement_id}/approve/")
        self.assertEqual(own.status_code, 400)
        self.assertIn("cannot approve", str(own.data["detail"]))
        approved = client_for(self.other_admin).post(f"/api/statements/{statement_id}/approve/")
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.data["state"], "approved")
        self.assertEqual(approved.data["approved_by"], "boss2")

    @override_settings(ALLOW_SELF_APPROVAL=True)
    def test_self_approval_can_be_allowed_for_a_one_person_office(self):
        statement_id = self.generate(self.admin).data["id"]
        self.assertEqual(client_for(self.admin).post(f"/api/statements/{statement_id}/approve/").status_code, 200)

    def test_only_administrators_approve(self):
        statement_id = self.generate(self.accounts).data["id"]
        for user in (self.accounts, self.keeper, self.auditor):
            self.assertEqual(client_for(user).post(f"/api/statements/{statement_id}/approve/").status_code, 403)

    def test_approved_statement_is_locked(self):
        statement_id = self.generate(self.accounts).data["id"]
        client_for(self.admin).post(f"/api/statements/{statement_id}/approve/")
        again = self.generate(self.accounts)
        self.assertEqual(again.status_code, 400)
        self.assertIn("already approved", str(again.data["year"]))
        statement = StockStatement.objects.get(pk=statement_id)
        statement.label = "Changed"
        with self.assertRaises(ImmutableRecordError):
            statement.save()
        with self.assertRaises(ImmutableRecordError):
            statement.delete()

    def test_csv_export(self):
        statement_id = self.generate(self.accounts).data["id"]
        response = client_for(self.auditor).get(f"/api/statements/{statement_id}/export/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Roll-forward", response.content.decode("utf-8-sig"))

    def test_config_endpoint(self):
        data = client_for(self.auditor).get("/api/statements/config/").data
        self.assertEqual(data["fiscal_year_start_month"], 7)


class CostTests(TestCase):
    def setUp(self):
        self.keeper = make_user(Role.STORE_KEEPER)
        self.accounts = make_user(Role.ACCOUNTS)
        for serial in ("COST0001", "COST0002"):
            stock.receive_modem(serial_number=serial, model_name="MODEL-X", user=self.keeper)

    def test_cost_is_recorded_on_receipt(self):
        response = client_for(self.keeper).post(
            "/api/modems/",
            {"serial_number": "NEW00001", "model_name": "M", "unit_cost": "1500.50", "supplier": "Huawei", "grn_no": "GRN-12"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["unit_cost"], "1500.50")
        self.assertEqual(response.data["grn_no"], "GRN-12")

    def test_negative_cost_is_rejected(self):
        response = client_for(self.keeper).post(
            "/api/modems/", {"serial_number": "NEW00002", "model_name": "M", "unit_cost": "-1"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_csv_import_reads_cost_columns(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        file = SimpleUploadedFile("s.csv", b"serial_number,model_name,unit_cost,supplier,grn_no\nIMP00001,M,99.50,ZTE,G-1\n")
        response = client_for(self.keeper).post("/api/modems/import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Modem.objects.get(serial_number="IMP00001").unit_cost, Decimal("99.50"))

    def test_uncosted_models_are_listed_and_cost_can_be_set_once(self):
        client = client_for(self.accounts)
        self.assertEqual(client.get("/api/statements/uncosted/").data, [{"model_name": "MODEL-X", "count": 2}])
        response = client.post("/api/statements/set-cost/", {"model_name": "MODEL-X", "unit_cost": "250.00"}, format="json")
        self.assertEqual(response.data, {"updated": 2})
        self.assertEqual(Modem.objects.get(serial_number="COST0001").unit_cost, Decimal("250.00"))
        note = StockMovement.objects.filter(modem__serial_number="COST0001").first()
        self.assertEqual(note.note, "Unit cost set to 250.00")
        again = client.post("/api/statements/set-cost/", {"model_name": "MODEL-X", "unit_cost": "999.00"}, format="json")
        self.assertEqual(again.data, {"updated": 0})
        self.assertEqual(Modem.objects.get(serial_number="COST0001").unit_cost, Decimal("250.00"))

    def test_only_accounts_and_administrators_set_costs(self):
        payload = {"model_name": "MODEL-X", "unit_cost": "250.00"}
        self.assertEqual(client_for(self.keeper).post("/api/statements/set-cost/", payload, format="json").status_code, 403)
        self.assertEqual(client_for(make_user(Role.AUDITOR)).post("/api/statements/set-cost/", payload, format="json").status_code, 403)
        self.assertEqual(client_for(make_user(Role.ADMIN)).post("/api/statements/set-cost/", payload, format="json").status_code, 200)
