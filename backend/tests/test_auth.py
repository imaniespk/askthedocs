import os
from unittest import TestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from asyncpg import UniqueViolationError
from fastapi import FastAPI
from fastapi.testclient import TestClient

from config_fixture import TEST_ENV

with patch.dict(os.environ, TEST_ENV):
    from app.routes import auth
    from app import dependencies


class AuthTests(TestCase):
    def setUp(self):
        self.enterContext(patch.object(auth.limits, "auth_attempts", auth.limits.RateLimit(60)))
        app = FastAPI()
        app.include_router(auth.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.pool = AsyncMock()
        self.get_pool = self.enterContext(patch.object(auth, "get_pool", return_value=self.pool))
        self.enterContext(patch.object(dependencies, "get_pool", return_value=self.pool))

    def test_profile_and_password_change(self):
        uid = uuid4()
        self.client.headers["Authorization"] = "Bearer " + auth.create_access_token(uid)
        self.pool.fetchval.side_effect = [0, "person@example.com", 0, 0, 1, 1]
        self.pool.fetchrow.return_value = dict(password_hash=auth.hash_password("original"), password_version=0)
        self.assertEqual(self.client.get("/auth/me").json(), {"email": "person@example.com"})
        body = {"current_password": "invalid", "password": "updated password"}
        self.assertEqual(self.client.post("/auth/change-password", json=body).status_code, 400)
        body["current_password"] = "original"
        result = self.client.post("/auth/change-password", json=body)
        self.assertEqual(dependencies.decode_token(result.json()["access_token"]), (uid, 1))
        self.assertEqual(self.client.get("/auth/me").status_code, 401)

    def register(self, password, email="person@example.com"):
        return self.client.post("/auth/register", json={"email": email, "password": password})

    def login(self, email, password):
        return self.client.post("/auth/login", json={"email": email, "password": password})

    def test_rejection_before_database_access(self):
        for password in ["", "short", " " * 12, "abcdefgh\x00", "a" * 73, "é" * 37]:
            with self.subTest(length=len(password)):
                self.assertEqual(self.register(password).status_code, 422)
        for submit in (self.login, lambda email, pw: self.register(pw, email)):
            self.assertEqual(submit("invalid", "test-password").status_code, 422)
        self.get_pool.assert_not_awaited()

    def test_login_and_registration_share_ip_limit(self):
        with patch.object(auth.settings, "auth_attempts_per_minute", 1):
            self.assertEqual(self.login("invalid", "password").status_code, 422)
            response = self.register("test-password")
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response.headers["Retry-After"]), 0)
        self.get_pool.assert_not_awaited()

    def test_validation_does_not_echo_passwords(self):
        for data in [{"password": "sensitive"}, {"email": "a@example.com", "password": ["sensitive"]}]:
            response = self.client.post("/auth/register", json=data)
            self.assertEqual(response.status_code, 422)
            self.assertIsInstance(response.json()["detail"], str)
            self.assertNotIn("sensitive", response.text)

    def test_registration_normalizes_email_and_preserves_password(self):
        self.pool.fetchrow.side_effect = [None, {"id": uuid4()}]
        password = " " + "é" * 35 + " "
        response = self.register(password, " Person@EXAMPLE.com ")
        self.assertEqual(response.status_code, 201)
        _, email, hashed = self.pool.fetchrow.call_args.args
        self.assertEqual(email, "person@example.com")
        self.assertTrue(auth.verify_password(password, hashed))
        self.assertNotIn(password, response.text)

    def test_duplicate_and_concurrent_registration(self):
        for results in [[{"id": uuid4()}], [None, UniqueViolationError()]]:
            self.pool.fetchrow.side_effect = results
            self.assertEqual(self.register("12345678").status_code, 409)

    def test_legacy_login(self):
        account = dict(email="Person@example.com", id=uuid4(), password_version=0,
                       password_hash=auth.hash_password("short"))
        self.pool.fetch.return_value = [account]
        self.assertEqual(self.login("person@example.com", "short").status_code, 200)
        self.pool.fetch.return_value = [account, dict(account, email="PERSON@example.com")]
        self.assertEqual(self.login("person@example.com", "short").status_code, 401)
        self.assertEqual(self.login(account["email"], "short").status_code, 200)

    def test_invalid_login_has_same_error_for_unknown_account(self):
        self.pool.fetch.return_value = []
        unknown = self.login("person@example.com", "wrong")
        self.pool.fetch.return_value = [dict(password_hash=auth.hash_password("correct"))]
        wrong = self.login("person@example.com", "wrong")
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(unknown.json(), wrong.json())
