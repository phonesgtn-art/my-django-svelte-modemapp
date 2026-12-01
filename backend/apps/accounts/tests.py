from django.core.cache import cache
from django.test import TestCase
from rest_framework.authtoken.models import Token

from apps.accounts.models import Role, User
from apps.core.testing import PASSWORD, client_for, make_user


class CapabilityTests(TestCase):
    def test_roles_map_to_expected_capabilities(self):
        self.assertTrue(make_user(Role.ADMIN).has_capability("users.manage"))
        keeper = make_user(Role.STORE_KEEPER)
        self.assertTrue(keeper.has_capability("issuing.write"))
        self.assertFalse(keeper.has_capability("customers.write"))
        engineer = make_user(Role.ENGINEER)
        self.assertTrue(engineer.has_capability("customers.write"))
        self.assertFalse(engineer.has_capability("issuing.write"))
        accounts = make_user(Role.ACCOUNTS)
        self.assertTrue(accounts.has_capability("statements.prepare"))
        self.assertFalse(accounts.has_capability("statements.approve"))
        self.assertEqual(make_user(Role.AUDITOR).capabilities, frozenset())

    def test_superuser_is_administrator(self):
        user = User.objects.create_superuser("root", password=PASSWORD)
        self.assertEqual(user.role, Role.ADMIN)
        self.assertTrue(user.has_capability("users.manage"))


class AuthApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user(Role.STORE_KEEPER, "keeper")

    def test_login_returns_token_and_capabilities(self):
        response = client_for().post(
            "/api/auth/login/", {"username": "keeper", "password": PASSWORD}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["token"])
        self.assertIn("issuing.write", response.data["user"]["capabilities"])

    def test_login_rejects_wrong_password(self):
        response = client_for().post(
            "/api/auth/login/", {"username": "keeper", "password": "wrong"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_inactive_user_cannot_log_in(self):
        self.user.is_active = False
        self.user.save()
        response = client_for().post(
            "/api/auth/login/", {"username": "keeper", "password": PASSWORD}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_logout_deletes_token(self):
        token = Token.objects.create(user=self.user)
        client = client_for()
        client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        self.assertEqual(client.post("/api/auth/logout/").status_code, 204)
        self.assertFalse(Token.objects.filter(user=self.user).exists())

    def test_me_requires_authentication(self):
        self.assertEqual(client_for().get("/api/auth/me/").status_code, 401)


class UserAdministrationTests(TestCase):
    payload = {"username": "new", "password": "Str0ng-pass-987", "role": "engineer"}

    def test_admin_can_create_user(self):
        admin = make_user(Role.ADMIN)
        response = client_for(admin).post("/api/users/", self.payload, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertTrue(User.objects.get(username="new").check_password("Str0ng-pass-987"))
        self.assertNotIn("password", response.data)

    def test_other_roles_cannot_list_or_create_users(self):
        for role in (Role.STORE_KEEPER, Role.ENGINEER, Role.ACCOUNTS, Role.AUDITOR):
            client = client_for(make_user(role))
            self.assertEqual(client.get("/api/users/").status_code, 403, role)
            self.assertEqual(client.post("/api/users/", self.payload, format="json").status_code, 403)

    def test_password_is_required_for_new_user(self):
        admin = make_user(Role.ADMIN)
        response = client_for(admin).post("/api/users/", {"username": "x", "role": "auditor"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_admin_cannot_deactivate_self(self):
        admin = make_user(Role.ADMIN)
        response = client_for(admin).patch(f"/api/users/{admin.pk}/", {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 400)
