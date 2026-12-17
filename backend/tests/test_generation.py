import os
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException
from openai import APIStatusError

from config_fixture import TEST_ENV

with patch.dict(os.environ, TEST_ENV):
    from app.routes import conversations as chat


def status_error(code):
    response = httpx.Response(code, request=httpx.Request("POST", "https://example.com"))
    return APIStatusError("private provider details", response=response, body=None)


class GenerationTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(chat.settings, "gemini_api_key", "test-only"))
        self.enterContext(patch.object(chat.settings, "gemini_model", "test-model"))
        self.primary = self.enterContext(
            patch.object(chat._openai.chat.completions, "create", AsyncMock())
        )
        self.client = self.enterContext(patch.object(chat.genai, "Client"))
        self.context = self.client.return_value.aio
        self.fallback = AsyncMock(return_value=SimpleNamespace(text=" backup "))
        self.context.__aenter__.return_value.models.generate_content = self.fallback

    async def test_primary_success_keeps_prompt_with_primary(self):
        choice = SimpleNamespace(message=SimpleNamespace(content=" primary "))
        self.primary.return_value = SimpleNamespace(choices=[choice])
        self.assertEqual(await chat._generate_answer("prompt"), "primary")
        self.client.assert_not_called()

    async def test_transient_failures_use_configured_model_and_close_client(self):
        for failure in (status_error(429), status_error(503), TimeoutError()):
            self.primary.side_effect = failure
            self.assertEqual(await chat._generate_answer("prompt"), "backup")
            self.fallback.assert_awaited_with(
                model="test-model", contents="prompt", config={"max_output_tokens": 1024}
            )
        self.assertEqual(self.context.__aexit__.await_count, 3)

    async def test_invalid_requests_and_disabled_fallback_do_not_forward_prompt(self):
        for status, key, expected in [(400, "test", 502), (401, "test", 502), (429, "", 503)]:
            self.primary.side_effect = status_error(status)
            with patch.object(chat.settings, "gemini_api_key", key), self.assertRaises(HTTPException) as error:
                await chat._generate_answer("prompt")
            self.assertEqual(error.exception.status_code, expected)
        self.client.assert_not_called()

    async def test_failed_or_empty_fallback_returns_safe_error(self):
        self.primary.side_effect = status_error(503)
        self.fallback.side_effect = [RuntimeError("private provider details"), SimpleNamespace(text=None)]
        for expected in (503, 502):
            with self.assertRaises(HTTPException) as error:
                await chat._generate_answer("prompt")
            self.assertEqual(error.exception.status_code, expected)
            self.assertNotIn("private", error.exception.detail)
