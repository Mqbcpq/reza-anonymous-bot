import asyncio

import pytest
from pydantic import SecretStr

from core import ai
from core.config import Settings


def make_settings(model: str = "nvidia/nemotron-3-ultra-550b-a55b") -> Settings:
    return Settings(
        database_url=SecretStr("postgresql://user:pass@localhost/db"),
        encryption_key=SecretStr("test-encryption-key"),
        admin_id=1,
        ai_api_key=SecretStr("test-api-key"),
        ai_model=model,
    )


class FakeResponse:
    def __init__(self, status_code: int, text: str, data: dict | None = None):
        self.status_code = status_code
        self.text = text
        self._data = data or {}
        self.headers = {}
        self.is_error = status_code >= 400

    def json(self):
        return self._data


def test_degraded_primary_uses_documented_fallback(monkeypatch):
    calls = []
    responses = [
        FakeResponse(
            400,
            '{"detail":"Function is DEGRADED function cannot be invoked"}',
        ),
        FakeResponse(
            200,
            "",
            {
                "choices": [
                    {
                        "message": {
                            "content": '{"reply":"سلام","needs_owner":false}'
                        }
                    }
                ]
            },
        ),
    ]

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers, json):
            calls.append(json)
            return responses.pop(0)

    monkeypatch.setattr(ai.httpx, "AsyncClient", FakeAsyncClient)
    reply, needs_owner = asyncio.run(
        ai.generate_reply(make_settings(), "سلام", conversation_id="fallback-test")
    )

    assert reply == "سلام"
    assert needs_owner is False
    assert calls[0]["model"] == "nvidia/nemotron-3-ultra-550b-a55b"
    assert calls[1]["model"] == ai.FALLBACK_MODEL
    assert calls[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert "reasoning_effort" not in calls[0]


def test_fallback_model_does_not_call_itself_again(monkeypatch):
    calls = []

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers, json):
            calls.append(json)
            return FakeResponse(
                400,
                '{"detail":"Function is DEGRADED function cannot be invoked"}',
            )

    monkeypatch.setattr(ai.httpx, "AsyncClient", FakeAsyncClient)

    with pytest.raises(RuntimeError, match="NVIDIA API HTTP 400"):
        asyncio.run(
            ai.generate_reply(
                make_settings(ai.FALLBACK_MODEL),
                "سلام",
                conversation_id="fallback-self-test",
            )
        )

    assert len(calls) == 1



@pytest.mark.parametrize(
    "content",
    [
        "پاسخ ساده بدون JSON",
        'پاسخ نهایی: {"reply":"سلام","needs_owner":false}',
        '{"reply":"سلام","needs_owner":"false"}',
        '{"reply":"","needs_owner":false}',
        '{"reply":"سلام","needs_owner":false} متن اضافه',
    ],
)
def test_malformed_or_unrouted_model_output_fails_closed(content):
    with pytest.raises(ValueError):
        ai._parse_reply(content)


def test_valid_owner_escalation_is_preserved():
    assert ai._parse_reply('{"reply":"نیاز به بررسی مدیر","needs_owner":true}') == (
        "نیاز به بررسی مدیر",
        True,
    )


def test_malformed_primary_uses_json_schema_fallback(monkeypatch):
    calls = []
    responses = [
        FakeResponse(
            200,
            "",
            {"choices": [{"message": {"content": "سلام! چطور می‌توانم کمک کنم؟"}}]},
        ),
        FakeResponse(
            200,
            "",
            {
                "choices": [
                    {
                        "message": {
                            "content": '{"reply":"خوبم، ممنون!","needs_owner":false}'
                        }
                    }
                ]
            },
        ),
    ]

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers, json):
            calls.append(json)
            return responses.pop(0)

    monkeypatch.setattr(ai.httpx, "AsyncClient", FakeAsyncClient)
    reply, needs_owner = asyncio.run(
        ai.generate_reply(make_settings(), "خوبی", conversation_id="format-fallback-test")
    )

    assert reply == "خوبم، ممنون!"
    assert needs_owner is False
    assert calls[0]["model"] == "nvidia/nemotron-3-ultra-550b-a55b"
    assert calls[1]["model"] == ai.FALLBACK_MODEL
    assert calls[1]["response_format"] == ai.JSON_RESPONSE_FORMAT


def test_temporary_provider_outage_retries_up_to_configured_attempts(monkeypatch):
    calls = []
    responses = [
        FakeResponse(503, '{"error":"temporary outage"}')
        for _ in range(ai.MAX_ATTEMPTS - 1)
    ] + [FakeResponse(200, "", {"ok": True})]

    class FakeAsyncClient:
        async def post(self, url, headers, json):
            calls.append(url)
            return responses.pop(0)

    async def no_wait(_delay):
        return None

    monkeypatch.setattr(ai.asyncio, "sleep", no_wait)

    response = asyncio.run(
        ai._post_with_retries(
            FakeAsyncClient(),
            "https://example.invalid/chat/completions",
            {},
            {},
            label="vision",
        )
    )

    assert response.status_code == 200
    assert len(calls) == ai.MAX_ATTEMPTS
