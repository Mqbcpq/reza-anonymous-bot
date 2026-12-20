import asyncio
import base64

from pydantic import SecretStr

from core import ai
from core.artifacts import generate_gemini_image
from core.config import Settings


class FakeResponse:
    status_code = 200
    text = ""
    headers = {}
    is_error = False

    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def make_settings(ai_provider="auto"):
    return Settings(
        database_url=SecretStr("postgresql://user:pass@localhost/db"),
        encryption_key=SecretStr("test-encryption-key"),
        admin_id=1,
        ai_provider=ai_provider,
        gemini_api_key=SecretStr("gemini-test-key"),
        notrack_api_key=SecretStr("notrack-test-key"),
    )


def test_gemini_vision_uses_gemini_developer_api(monkeypatch):
    calls = []

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers, json):
            calls.append((url, headers, json))
            return FakeResponse({
                "candidates": [{
                    "content": {"parts": [{"text": "یک گربه روی مبل دیده می‌شود."}]}
                }]
            })

    monkeypatch.setattr(ai.httpx, "AsyncClient", FakeAsyncClient)
    answer = asyncio.run(
        ai._generate_gemini_vision_reply(
            make_settings(), b"fake-image", "image/jpeg", "این عکس چیست؟"
        )
    )

    assert "گربه" in answer
    assert calls[0][0].endswith("/models/gemini-3.8-flash:generateContent")
    assert calls[0][1]["x-goog-api-key"] == "gemini-test-key"
    assert calls[0][2]["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "image/jpeg"


def test_gemini_image_generation_extracts_inline_image(monkeypatch):
    raw = b"generated-png-bytes"
    encoded = base64.b64encode(raw).decode("ascii")
    calls = []

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers, json):
            calls.append((url, headers, json))
            return FakeResponse({
                "candidates": [{
                    "finishReason": "STOP",
                    "content": {
                        "parts": [{
                            "inlineData": {
                                "mimeType": "image/png",
                                "data": encoded,
                            }
                        }]
                    },
                }]
            })

    import core.artifacts as artifacts
    monkeypatch.setattr(artifacts.httpx, "AsyncClient", FakeAsyncClient)
    photo = asyncio.run(
        generate_gemini_image(
            "gemini-test-key",
            "gemini-3.1-flash-image",
            "یک منظره کوهستانی بساز",
        )
    )

    assert photo.filename.endswith(".png")
    assert calls[0][0].endswith("/models/gemini-3.1-flash-image:generateContent")
    assert calls[0][2]["generationConfig"]["responseModalities"] == ["TEXT", "IMAGE"]



def test_notrack_text_reply_uses_openai_compatible_chat_api(monkeypatch):
    calls = []

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers, json):
            calls.append((url, headers, json))
            return FakeResponse({
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": '{"reply":"سلام، خوبی؟","needs_owner":false}',
                    }
                }]
            })

    monkeypatch.setattr(ai.httpx, "AsyncClient", FakeAsyncClient)
    reply, needs_owner = asyncio.run(
        ai.generate_reply(make_settings(ai_provider="notrack"), "سلام", conversation_id="notrack-text-test")
    )

    assert reply == "سلام، خوبی؟"
    assert needs_owner is False
    assert calls[0][0] == "https://api.notrack.ai/v1/chat/completions"
    assert calls[0][1]["Authorization"] == "Bearer notrack-test-key"
    assert calls[0][2]["model"] == "notrack-uncensored"
    assert calls[0][2]["response_format"] == {"type": "json_object"}
    assert calls[0][2]["messages"][0]["role"] == "system"
