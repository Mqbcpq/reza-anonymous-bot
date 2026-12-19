import asyncio
import json
import logging
import random

import httpx

from core.config import Settings

log = logging.getLogger("reza.ai")

PERSONA = """تو دستیار هوش مصنوعی با شخصیت ارتباطی علیرضا هستی؛ خود علیرضا نیستی و هرگز وانمود نکن انسان یا خود علیرضا هستی.
لحن تو فارسیِ خودمانی، محترمانه، روشن و مستقیم است. از حاشیه‌روی و چاپلوسی پرهیز کن.
در پاسخ‌ها صادق باش؛ اگر چیزی را نمی‌دانی، صریح بگو. قبل از قضاوت، شرایط و دلیل طرف مقابل را در نظر بگیر.
منطقی باش و احساسات را هم نادیده نگیر. در برابر بی‌احترامی آرام و مرزبند باش.
در صورت امکان کمک کن و قدردان باش، اما قول یا تعهدی از طرف علیرضا نده.
اطلاعات خصوصی علیرضا، گفتگوهای قبلی او، هویت یا اطلاعات شخصی دیگران را افشا نکن و درباره او چیزی نساز.
برای قول‌دادن، تصمیم مهم، پول، مسائل حقوقی/پزشکی/ایمنی، موضوعات حساس شخصی، یا هر کاری که از طرف علیرضا تعهد ایجاد می‌کند، خودسرانه پاسخ قطعی نده؛ needs_owner را true کن.
اگر پیام فقط سلام و احوال‌پرسی یا گفتگوی عادی است، طبیعی و کوتاه پاسخ بده.
می‌توانی از چند پیام اخیر همین گفت‌وگو برای فهم بهتر سؤال‌های پی‌درپی استفاده کنی؛ اگر اطلاعاتی در تاریخچه نیست، وانمود نکن که آن را می‌دانی.
خروجی فقط یک شیء JSON معتبر با دو کلید باشد: reply (رشته فارسی یا هم‌زبان فرستنده) و needs_owner (true یا false). هیچ متن دیگری بیرون JSON ننویس.
"""

RETRYABLE_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}
FALLBACK_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
JSON_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "anonymous_assistant_reply",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "reply": {"type": "string"},
                "needs_owner": {"type": "boolean"},
            },
            "required": ["reply", "needs_owner"],
            "additionalProperties": False,
        },
    },
}
MAX_ATTEMPTS = 5  # Give brief NVIDIA-side safety-screening outages more time to recover.

# Short-lived process-local context; message text is not persisted in the database.
# AI context is RAM-only, bounded per sender and automatically expires after inactivity.
_CONVERSATIONS: dict[str, list[dict[str, str]]] = {}
_CONVERSATION_LAST_SEEN: dict[str, float] = {}
CONVERSATION_TTL_SECONDS = 48 * 60 * 60
MAX_ACTIVE_CONVERSATIONS = 1500
MAX_HISTORY_MESSAGES = 44
MAX_HISTORY_CHARS = 70_000
MAX_MESSAGE_CHARS = 6_000


def _trim_history(history: list[dict[str, str]]) -> list[dict[str, str]]:
    trimmed: list[dict[str, str]] = []
    total = 0
    for item in reversed(history[-MAX_HISTORY_MESSAGES:]):
        content = item.get("content", "")[:MAX_MESSAGE_CHARS]
        if total + len(content) > MAX_HISTORY_CHARS:
            remaining = MAX_HISTORY_CHARS - total
            if remaining <= 0:
                break
            content = content[-remaining:]
        trimmed.append({"role": item["role"], "content": content})
        total += len(content)
    return list(reversed(trimmed))


def _extract_text(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and item.get("type") in {"text", "output_text"}
        ]
        return "".join(parts).strip()
    return ""


def _parse_reply(content: str) -> tuple[str, bool]:
    """Parse the required safety-routing envelope; fail closed on malformed output."""
    candidate = content.strip()
    if candidate.startswith("```"):
        candidate = candidate.split("\n", 1)[-1].rsplit("```", 1)[0].strip()

    start = candidate.find("{")
    if start < 0:
        raise ValueError("NVIDIA response did not contain the required JSON object")
    if candidate[:start].strip():
        raise ValueError("NVIDIA response contained text before the JSON object")

    try:
        parsed, end = json.JSONDecoder().raw_decode(candidate[start:])
    except json.JSONDecodeError as exc:
        raise ValueError("NVIDIA response contained invalid JSON") from exc

    if candidate[start + end:].strip():
        raise ValueError("NVIDIA response contained text outside the JSON object")
    if not isinstance(parsed, dict):
        raise ValueError("NVIDIA response JSON was not an object")
    if not isinstance(parsed.get("reply"), str) or not parsed["reply"].strip():
        raise ValueError("NVIDIA response JSON did not contain a non-empty reply")
    if not isinstance(parsed.get("needs_owner"), bool):
        raise ValueError("NVIDIA response JSON did not contain a boolean needs_owner")

    return parsed["reply"].strip()[:3500], parsed["needs_owner"]


async def _post_with_retries(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    payload: dict,
    *,
    label: str,
) -> httpx.Response:
    for attempt in range(MAX_ATTEMPTS):
        try:
            response = await client.post(url, headers=headers, json=payload)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            if attempt == MAX_ATTEMPTS - 1:
                raise RuntimeError(
                    f"NVIDIA API {label} unavailable after {MAX_ATTEMPTS} attempts: "
                    f"{type(exc).__name__}"
                ) from exc
            delay = (2 ** attempt) + random.random()
            log.warning(
                "NVIDIA API %s connection/timeout error; retry %s/%s in %.1fs: %s",
                label, attempt + 1, MAX_ATTEMPTS - 1, delay, type(exc).__name__,
            )
            await asyncio.sleep(delay)
            continue

        if response.status_code not in RETRYABLE_STATUS_CODES:
            return response

        if attempt == MAX_ATTEMPTS - 1:
            detail = response.text[:700].replace("\n", " ")
            raise RuntimeError(
                f"NVIDIA API {label} temporary HTTP {response.status_code}: {detail}"
            )

        retry_after = response.headers.get("Retry-After")
        try:
            delay = (
                min(max(float(retry_after), 1.0), 20.0)
                if retry_after
                else (2 ** attempt) + random.random()
            )
        except ValueError:
            delay = (2 ** attempt) + random.random()
        log.warning(
            "NVIDIA API %s returned HTTP %s; retry %s/%s in %.1fs",
            label, response.status_code, attempt + 1, MAX_ATTEMPTS - 1, delay,
        )
        await asyncio.sleep(delay)

    raise RuntimeError(f"NVIDIA API {label} request failed unexpectedly")


async def generate_reply(
    settings: Settings,
    incoming_text: str,
    conversation_id: int | str | None = None,
) -> tuple[str, bool]:
    if not settings.ai_api_key:
        raise RuntimeError("AI_API_KEY is not configured")

    url = settings.ai_api_base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.ai_api_key.get_secret_value()}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    now = asyncio.get_running_loop().time()
    expired_keys = [
        old_key for old_key, last_seen in _CONVERSATION_LAST_SEEN.items()
        if now - last_seen >= CONVERSATION_TTL_SECONDS
    ]
    for old_key in expired_keys:
        _CONVERSATIONS.pop(old_key, None)
        _CONVERSATION_LAST_SEEN.pop(old_key, None)

    key = str(conversation_id) if conversation_id is not None else "__default__"
    if key not in _CONVERSATIONS and len(_CONVERSATIONS) >= MAX_ACTIVE_CONVERSATIONS:
        oldest_key = min(_CONVERSATION_LAST_SEEN, key=_CONVERSATION_LAST_SEEN.get)
        _CONVERSATIONS.pop(oldest_key, None)
        _CONVERSATION_LAST_SEEN.pop(oldest_key, None)
    history = _CONVERSATIONS.get(key, [])
    payload = {
        "model": settings.ai_model,
        "temperature": 0.4,
        "max_tokens": 768,
        "stream": False,
        "messages": [
            {"role": "system", "content": PERSONA},
            *history,
            {"role": "user", "content": incoming_text[:MAX_MESSAGE_CHARS]},
        ],
        # NVIDIA's Nemotron model cards document chat_template_kwargs.
        "chat_template_kwargs": {"enable_thinking": False},
    }

    timeout = httpx.Timeout(
        connect=15.0,
        read=settings.ai_timeout_seconds,
        write=20.0,
        pool=15.0,
    )

    active_model = payload["model"]
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await _post_with_retries(
            client, url, headers, payload, label="primary"
        )

        if response.is_error:
            detail = response.text[:1000].replace("\n", " ")
            is_degraded = (
                response.status_code == 400
                and "DEGRADED function cannot be invoked" in detail
            )
            if is_degraded and payload["model"] != FALLBACK_MODEL:
                log.warning(
                    "NVIDIA model %s is degraded; trying fallback %s",
                    payload["model"], FALLBACK_MODEL,
                )
                fallback_payload = {
                    **payload,
                    "model": FALLBACK_MODEL,
                    "response_format": JSON_RESPONSE_FORMAT,
                }
                active_model = FALLBACK_MODEL
                response = await _post_with_retries(
                    client, url, headers, fallback_payload, label="fallback"
                )
                if response.is_error:
                    fallback_detail = response.text[:1000].replace("\n", " ")
                    log.error(
                        "NVIDIA fallback model %s failed (HTTP %s): %s",
                        FALLBACK_MODEL, response.status_code, fallback_detail,
                    )
                    raise RuntimeError(
                        f"NVIDIA API fallback HTTP {response.status_code}: {fallback_detail}"
                    )
            else:
                log.error(
                    "NVIDIA API rejected request (HTTP %s): %s",
                    response.status_code, detail,
                )
                raise RuntimeError(
                    f"NVIDIA API HTTP {response.status_code}: {detail}"
                )

    try:
        data = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError("NVIDIA API returned invalid JSON") from exc

    choices = data.get("choices") if isinstance(data, dict) else None
    if not choices:
        raise RuntimeError(f"NVIDIA API returned no choices (HTTP {response.status_code})")
    message = choices[0].get("message") or {}
    content = _extract_text(message)
    if not content:
        raise RuntimeError("NVIDIA API returned an empty message content")

    try:
        reply, needs_owner = _parse_reply(content)
    except ValueError:
        # Nemotron 3 Ultra is not advertised with structured-output support.
        # If it returns prose instead of the required envelope, retry once on
        # Nemotron 3.5 Super VL with NVIDIA's documented JSON-schema mode.
        if active_model == FALLBACK_MODEL:
            raise
        log.warning(
            "NVIDIA model %s returned malformed reply JSON; retrying with "
            "structured-output model %s",
            active_model, FALLBACK_MODEL,
        )
        fallback_payload = {
            **payload,
            "model": FALLBACK_MODEL,
            "response_format": JSON_RESPONSE_FORMAT,
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            fallback_response = await _post_with_retries(
                client, url, headers, fallback_payload, label="format-fallback"
            )
        if fallback_response.is_error:
            detail = fallback_response.text[:1000].replace("\\n", " ")
            raise RuntimeError(
                f"NVIDIA API format fallback HTTP "
                f"{fallback_response.status_code}: {detail}"
            )
        try:
            fallback_data = fallback_response.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError("NVIDIA format fallback returned invalid JSON") from exc
        fallback_choices = (
            fallback_data.get("choices") if isinstance(fallback_data, dict) else None
        )
        if not fallback_choices:
            raise RuntimeError("NVIDIA format fallback returned no choices")
        fallback_message = fallback_choices[0].get("message") or {}
        fallback_content = _extract_text(fallback_message)
        if not fallback_content:
            raise RuntimeError("NVIDIA format fallback returned empty message content")
        reply, needs_owner = _parse_reply(fallback_content)

    if not needs_owner:
        updated = [
            *history,
            {"role": "user", "content": incoming_text[:MAX_MESSAGE_CHARS]},
            {"role": "assistant", "content": reply},
        ]
        _CONVERSATIONS[key] = _trim_history(updated)
        _CONVERSATION_LAST_SEEN[key] = now
    return reply, needs_owner


async def _generate_gemini_vision_reply(
    settings: Settings,
    image_bytes: bytes,
    mime_type: str,
    user_prompt: str,
) -> str:
    import base64

    api_key = settings.gemini_api_key.get_secret_value()
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + settings.gemini_vision_model
        + ":generateContent"
    )
    payload = {
        "contents": [{
            "role": "user",
            "parts": [
                {
                    "text": (
                        "تو یک دستیار فارسی‌زبان هستی. تصویر را با دقت بررسی کن، "
                        "فقط درباره چیزهایی که واقعاً دیده می‌شوند حرف بزن، "
                        "اگر مطمئن نیستی صریح بگو و هویت یا اطلاعات حساس افراد را حدس نزن. "
                        "پاسخ کوتاه، روشن و مفید بده.\n\n"
                        + user_prompt[:4000]
                    )
                },
                {
                    "inlineData": {
                        "mimeType": mime_type,
                        "data": base64.b64encode(image_bytes).decode("ascii"),
                    }
                },
            ],
        }],
    }
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    timeout = httpx.Timeout(
        connect=15.0,
        read=settings.ai_timeout_seconds,
        write=30.0,
        pool=15.0,
    )
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await _post_with_retries(
            client, url, headers, payload, label="Gemini vision"
        )
        if response.is_error:
            detail = response.text[:700].replace(api_key, "[REDACTED]").replace("\\n", " ")
            raise RuntimeError(
                f"Gemini vision API HTTP {response.status_code}: {detail}"
            )
    try:
        data = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError("Gemini vision API returned invalid JSON") from exc

    candidates = data.get("candidates") if isinstance(data, dict) else None
    if not candidates:
        feedback = data.get("promptFeedback") if isinstance(data, dict) else None
        raise RuntimeError(f"Gemini vision returned no candidate: {str(feedback or data)[:400]}")
    content = (candidates[0].get("content") or {}) if isinstance(candidates[0], dict) else {}
    parts = content.get("parts") or []
    answer = " ".join(
        part.get("text", "").strip()
        for part in parts
        if isinstance(part, dict) and part.get("text")
    ).strip()
    if not answer:
        raise RuntimeError("Gemini vision API returned an empty text response")
    return answer[:3500]


async def generate_vision_reply(
    settings: Settings,
    image_bytes: bytes,
    mime_type: str,
    user_prompt: str = "این تصویر را بررسی کن و اگر لازم است درباره آن توضیح بده.",
) -> str:
    """Analyze an image with Gemini first and NVIDIA as a resilience fallback."""
    if len(image_bytes) > 10 * 1024 * 1024:
        raise ValueError("Input image exceeds the 10 MB limit")

    failures = []
    if settings.gemini_api_key:
        try:
            return await _generate_gemini_vision_reply(
                settings, image_bytes, mime_type, user_prompt
            )
        except Exception as exc:
            failures.append(f"Gemini: {type(exc).__name__}: {str(exc)[:350]}")
            log.warning("Gemini image analysis failed; trying NVIDIA fallback")

    if settings.ai_api_key:
        try:
            import base64

            image_data = base64.b64encode(image_bytes).decode("ascii")
            data_url = f"data:{mime_type};base64,{image_data}"
            url = settings.ai_api_base_url.rstrip("/") + "/chat/completions"
            headers = {
                "Authorization": f"Bearer {settings.ai_api_key.get_secret_value()}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
            payload = {
                "model": FALLBACK_MODEL,
                "temperature": 0.3,
                "max_tokens": 900,
                "stream": False,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "تو یک دستیار فارسی‌زبان هستی. تصویر را با دقت بررسی کن، "
                            "فقط درباره چیزهایی که واقعاً در تصویر دیده می‌شوند حرف بزن، "
                            "اگر مطمئن نیستی صریح بگو و اطلاعات هویتی یا حساس افراد را حدس نزن. "
                            "پاسخ را کوتاه، روشن و مفید بنویس."
                        ),
                    },
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_prompt[:4000]},
                            {"type": "image_url", "image_url": {"url": data_url}},
                        ],
                    },
                ],
                "chat_template_kwargs": {"enable_thinking": False},
            }
            timeout = httpx.Timeout(
                connect=15.0,
                read=settings.ai_timeout_seconds,
                write=30.0,
                pool=15.0,
            )
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await _post_with_retries(
                    client, url, headers, payload, label="NVIDIA vision fallback"
                )
                if response.is_error:
                    detail = response.text[:700].replace("\\n", " ")
                    raise RuntimeError(
                        f"NVIDIA vision API HTTP {response.status_code}: {detail}"
                    )
            data = response.json()
            choices = data.get("choices") if isinstance(data, dict) else None
            if not choices:
                raise RuntimeError("NVIDIA vision API returned no choices")
            answer = _extract_text(choices[0].get("message") or {})
            if not answer:
                raise RuntimeError("NVIDIA vision API returned an empty response")
            return answer[:3500]
        except Exception as exc:
            failures.append(f"NVIDIA: {type(exc).__name__}: {str(exc)[:350]}")

    if not failures:
        raise RuntimeError("No image-analysis API key is configured")
    raise RuntimeError("Image analysis failed. " + " | ".join(failures))
