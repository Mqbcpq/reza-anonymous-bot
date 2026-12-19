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
