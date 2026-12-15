import os
from unittest import TestCase
from unittest.mock import patch

from pydantic import ValidationError

from config_fixture import TEST_ENV

with patch.dict(os.environ, TEST_ENV):
    from app.config import Settings


class ConfigurationTests(TestCase):
    def load(self, env):
        with patch.dict(os.environ, env, clear=True):
            return Settings(_env_file=None)

    def test_required_credentials(self):
        for key in ("JWT_SECRET", "DATABASE_URL", "OPENAI_API_KEY"):
            with self.subTest(key=key), self.assertRaises(ValidationError) as error:
                self.load({k: v for k, v in TEST_ENV.items() if k != key})
            self.assertIn(key.lower(), str(error.exception))
            for secret in TEST_ENV.values():
                if secret:
                    self.assertNotIn(secret, str(error.exception))

    def test_invalid_values(self):
        cases = {
            "JWT_SECRET": ["", " ", "a" * 32, "ab" * 15 + "c", "replace-with-a-long-random-string"],
            "DATABASE_URL": ["", "sqlite:///test", "postgresql://", "postgresql://<password>@db/test"],
            "OPENAI_API_KEY": [" ", "sk-..."],
            "JWT_EXPIRE_MINUTES": ["0", "-1"],
            "MAX_UPLOAD_SIZE_MB": ["0"],
            "ENV": ["prodution"],
        }
        for key, values in cases.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValidationError):
                    self.load({**TEST_ENV, key: value})

    def test_production_without_gemini(self):
        env = {**TEST_ENV, "ENV": "production"}
        del env["GEMINI_API_KEY"]
        settings = self.load(env)
        self.assertEqual(settings.env, "production")
        self.assertEqual(settings.gemini_api_key, "")
        for secret in TEST_ENV.values():
            if secret:
                self.assertNotIn(secret, repr(settings))
