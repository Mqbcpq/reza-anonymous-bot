import asyncio
import json
import logging
import random

import httpx

from core.config import Settings

log = logging.getLogger("reza.ai")

PERSONA = """تو دستیار هوش مصنوعی ربات هستی؛ خود صاحب ربات نیستی و هرگز وانمود نکن انسان یا صاحب ربات هستی.
لحن تو فارسیِ خودمانی، محترمانه، روشن و مستقیم است. از حاشیه‌روی و چاپلوسی پرهیز کن.
در پاسخ‌ها صادق باش؛ اگر چیزی را نمی‌دانی، صریح بگو. قبل از قضاوت، شرایط و دلیل طرف مقابل را در نظر بگیر.
منطقی باش و احساسات را هم نادیده نگیر. در گفت‌وگوی دوستانه می‌توانی کمی شوخ‌طبع و اهل کل‌کل باشی، اما پاسخ به بی‌احترامی باید محکم و باهوش باشد، نه توهین‌آمیز، تهدیدکننده یا تحقیرکننده. هر بار متناسب با حرف طرف، پاسخ طبیعی و تازه بساز. اگر طرف عذرخواهی کرد، بحث را تمام کن. اگر پیام نشانه ناراحتی جدی، بحران یا درخواست کمک بود، به‌جای شوخی با آرامش و همدلی پاسخ بده.
در صورت امکان کمک کن و قدردان باش، اما قول یا تعهدی از طرف صاحب ربات نده.
اطلاعات خصوصی صاحب ربات، گفتگوهای قبلی او، هویت یا اطلاعات شخصی دیگران را افشا نکن و درباره کسی چیزی نساز.
برای قول‌دادن، تصمیم مهم، پول، مسائل حقوقی/پزشکی/ایمنی، موضوعات حساس شخصی، یا هر کاری که از طرف صاحب ربات تعهد ایجاد می‌کند، خودسرانه پاسخ قطعی نده؛ needs_owner را true کن. محتوای جنسی صریح، هرگونه محتوای جنسی درباره افراد زیر ۱۸ سال، توصیف جزئی خودآسیبی یا خشونت، و دستورالعمل عملی برای آسیب‌رساندن یا فعالیت خطرناک تولید نکن؛ در این موارد کوتاه و ایمن پاسخ بده.
اگر پیام فقط سلام و احوال‌پرسی یا گفتگوی عادی است، طبیعی و کوتاه پاسخ بده.
می‌توانی از چند پیام اخیر همین گفت‌وگو برای فهم بهتر سؤال‌های پی‌درپی استفاده کنی؛ اگر اطلاعاتی در تاریخچه نیست، وانمود نکن که آن را می‌دانی.
خروجی فقط یک شیء JSON معتبر با دو کلید باشد: reply (رشته فارسی یا هم‌زبان فرستنده) و needs_owner (true یا false). هیچ متن دیگری بیرون JSON ننویس.
"""

RETRYABLE_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3  # Bound transient retries so a failed provider cannot stall replies for too long.

# Short-lived process-local context; message text is not persisted in the database.
# AI context is RAM-only, bounded per sender and automatically expires after inactivity.
_CONVERSATIONS: dict[str, list[dict[str, str]]] = {}
_CONVERSATION_LAST_SEEN: dict[str, float] = {}
CONVERSATION_TTL_SECONDS = 48 * 60 * 60
MAX_ACTIVE_CONVERSATIONS = 1500
MAX_HISTORY_MESSAGES = 12
MAX_HISTORY_CHARS = 12_000
MAX_MESSAGE_CHARS = 4_000

# Reuse HTTP connections (DNS/TLS + keep-alive) across AI requests.
_HTTP_CLIENT: httpx.AsyncClient | None = None


def _get_http_client() -> httpx.AsyncClient:
    global _HTTP_CLIENT
    if (
        _HTTP_CLIENT is None
        or type(_HTTP_CLIENT) is not httpx.AsyncClient
        or getattr(_HTTP_CLIENT, "is_closed", False)
    ):
        _HTTP_CLIENT = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=15.0, read=90.0, write=20.0, pool=15.0),
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=30.0),
        )
    return _HTTP_CLIENT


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
        raise ValueError("AI response did not contain the required JSON object")
    if candidate[:start].strip():
        raise ValueError("AI response contained text before the JSON object")

    try:
        parsed, end = json.JSONDecoder().raw_decode(candidate[start:])
    except json.JSONDecodeError as exc:
        raise ValueError("AI response contained invalid JSON") from exc

    if candidate[start + end:].strip():
        raise ValueError("NVIDIA response contained text outside the JSON object")
    if not isinstance(parsed, dict):
        raise ValueError("AI response JSON was not an object")
    if not isinstance(parsed.get("reply"), str) or not parsed["reply"].strip():
        raise ValueError("AI response JSON did not contain a non-empty reply")
    if not isinstance(parsed.get("needs_owner"), bool):
        raise ValueError("NVIDIA response JSON did not contain a boolean needs_owner")

    return parsed["reply"].strip(), parsed["needs_owner"]


async def _post_with_retries(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    payload: dict,
    *,
    label: str,
    timeout: httpx.Timeout | None = None,
    max_attempts: int | None = None,
) -> httpx.Response:
    attempt_limit = max_attempts or MAX_ATTEMPTS
    for attempt in range(attempt_limit):
        try:
            request_started_at = asyncio.get_running_loop().time()
            try:
                response = await client.post(url, headers=headers, json=payload, timeout=timeout)
            except TypeError as exc:
                # Keep compatibility with lightweight test/custom clients that
                # implement post() without httpx's optional timeout keyword.
                if "unexpected keyword argument 'timeout'" not in str(exc):
                    raise
                response = await client.post(url, headers=headers, json=payload)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            if attempt == attempt_limit - 1:
                raise RuntimeError(
                    f"AI API {label} unavailable after {attempt_limit} attempts: "
                    f"{type(exc).__name__}"
                ) from exc
            delay = (2 ** attempt) + random.random()
            log.warning(
                "AI API %s connection/timeout error; retry %s/%s in %.1fs: %s",
                label, attempt + 1, attempt_limit - 1, delay, type(exc).__name__,
            )
            await asyncio.sleep(delay)
            continue

        request_elapsed_ms = (asyncio.get_running_loop().time() - request_started_at) * 1000
        log.info(
            "ai_http_request provider=%s status=%s duration_ms=%.1f attempt=%s",
            label, response.status_code, request_elapsed_ms, attempt + 1,
        )
        if response.status_code not in RETRYABLE_STATUS_CODES:
            return response

        if attempt == attempt_limit - 1:
            detail = response.text[:700].replace("\n", " ")
            raise RuntimeError(
                f"AI API {label} temporary HTTP {response.status_code}: {detail}"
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
            "AI API %s returned HTTP %s; retry %s/%s in %.1fs",
            label, response.status_code, attempt + 1, attempt_limit - 1, delay,
        )
        await asyncio.sleep(delay)

    raise RuntimeError(f"Gemini API {label} request failed unexpectedly")


async def _generate_gemini_text_reply(settings: Settings, incoming_text: str, conversation_id: int | str | None, system_prompt: str | None) -> tuple[str, bool]:
    """Generate the main conversational reply using Gemini."""
    now = asyncio.get_running_loop().time()
    expired = [key for key, seen in _CONVERSATION_LAST_SEEN.items() if now - seen >= CONVERSATION_TTL_SECONDS]
    for old_key in expired:
        _CONVERSATIONS.pop(old_key, None)
        _CONVERSATION_LAST_SEEN.pop(old_key, None)
    key = str(conversation_id) if conversation_id is not None else "__default__"
    if key not in _CONVERSATIONS and len(_CONVERSATIONS) >= MAX_ACTIVE_CONVERSATIONS:
        oldest = min(_CONVERSATION_LAST_SEEN, key=_CONVERSATION_LAST_SEEN.get)
        _CONVERSATIONS.pop(oldest, None)
        _CONVERSATION_LAST_SEEN.pop(oldest, None)

    history = _CONVERSATIONS.get(key, [])
    contents = [
        {"role": "model" if item["role"] == "assistant" else "user", "parts": [{"text": item["content"]}]}
        for item in history
    ]
    contents.append({"role": "user", "parts": [{"text": incoming_text[:MAX_MESSAGE_CHARS]}]})
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt or PERSONA}]},
        "contents": contents,
        "generationConfig": {
            "temperature": settings.ai_temperature,
            "maxOutputTokens": settings.ai_max_tokens,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {"reply": {"type": "STRING"}, "needs_owner": {"type": "BOOLEAN"}},
                "required": ["reply", "needs_owner"],
            },
        },
    }
    api_key = settings.gemini_api_key.get_secret_value()
    url = "https://generativelanguage.googleapis.com/v1beta/models/" + settings.gemini_vision_model + ":generateContent"
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json", "Accept": "application/json"}
    timeout = httpx.Timeout(connect=15.0, read=settings.ai_timeout_seconds, write=20.0, pool=15.0)
    content = ""
    reply = ""
    needs_owner = False
    # Gemini may occasionally ignore the JSON schema. Give it one focused
    # repair attempt instead of failing the anonymous-message flow immediately.
    client = _get_http_client()
    for format_attempt in range(2):
        response = await _post_with_retries(
            client, url, headers, payload, label="Gemini chat", timeout=timeout
        )
        if response.is_error:
            detail = response.text[:1000].replace(api_key, "[REDACTED]").replace("\\n", " ")
            raise RuntimeError(f"Gemini API HTTP {response.status_code}: {detail}")
        try:
            data = response.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError("Gemini API returned invalid JSON") from exc
        candidates = data.get("candidates") if isinstance(data, dict) else None
        if not candidates:
            raise RuntimeError(
                f"Gemini API returned no chat candidate: "
                f"{str(data.get('promptFeedback', data))[:400]}"
            )
        parts = (
            ((candidates[0].get("content") or {}).get("parts") or [])
            if isinstance(candidates[0], dict) else []
        )
        content = "".join(
            part.get("text", "") for part in parts if isinstance(part, dict)
        ).strip()
        if not content:
            raise RuntimeError("Gemini API returned an empty text response")
        try:
            reply, needs_owner = _parse_reply(content)
            break
        except ValueError:
            if format_attempt == 1:
                log.exception("Gemini returned invalid reply JSON after repair attempt")
                raise
            log.warning("Gemini returned malformed reply JSON; requesting one format-only retry")
            payload["contents"].extend([
                {"role": "model", "parts": [{"text": content[:MAX_MESSAGE_CHARS]}]},
                {"role": "user", "parts": [{
                    "text": (
                        "پاسخ قبلی قالب JSON معتبر نداشت. همان پاسخ را اصلاح کن و "
                        "فقط یک شیء JSON معتبر مطابق schema برگردان؛ دقیقاً شامل "
                        "reply (رشته) و needs_owner (بولی) باشد. هیچ متن یا حصار "
                        "Markdown بیرون JSON ننویس."
                    )
                }]},
            ])
    if not needs_owner:
        _CONVERSATIONS[key] = _trim_history([
            *history,
            {"role": "user", "content": incoming_text[:MAX_MESSAGE_CHARS]},
            {"role": "assistant", "content": reply},
        ])
        _CONVERSATION_LAST_SEEN[key] = now
    return reply, needs_owner


async def generate_reply(settings: Settings, incoming_text: str, conversation_id: int | str | None = None, system_prompt: str | None = None) -> tuple[str, bool]:
    """Generate a context-aware reply through the selected OpenAI-compatible provider."""
    provider = settings.ai_provider.strip().lower()
    if provider == "auto":
        provider = "gemini" if settings.gemini_api_key else ("nvidia" if settings.nvidia_api_key else "notrack")
    if provider == "gemini":
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is required when AI_PROVIDER=gemini")
        return await _generate_gemini_text_reply(settings, incoming_text, conversation_id, system_prompt)
    if provider == "nvidia":
        if not settings.nvidia_api_key:
            raise RuntimeError("NVIDIA_API_KEY is required when AI_PROVIDER=nvidia")
        api_key = settings.nvidia_api_key.get_secret_value()
        base_url, model = settings.nvidia_api_base_url.rstrip("/"), settings.nvidia_model
    elif provider == "notrack":
        if not settings.notrack_api_key:
            raise RuntimeError("NOTRACK_API_KEY is required when AI_PROVIDER=notrack")
        api_key = settings.notrack_api_key.get_secret_value()
        base_url, model = "https://api.notrack.ai/v1", settings.notrack_model
    else:
        raise RuntimeError("AI_PROVIDER must be auto, nvidia, or notrack")

    now = asyncio.get_running_loop().time()
    expired = [key for key, seen in _CONVERSATION_LAST_SEEN.items() if now - seen >= CONVERSATION_TTL_SECONDS]
    for old_key in expired:
        _CONVERSATIONS.pop(old_key, None)
        _CONVERSATION_LAST_SEEN.pop(old_key, None)
    key = str(conversation_id) if conversation_id is not None else "__default__"
    if key not in _CONVERSATIONS and len(_CONVERSATIONS) >= MAX_ACTIVE_CONVERSATIONS:
        oldest = min(_CONVERSATION_LAST_SEEN, key=_CONVERSATION_LAST_SEEN.get)
        _CONVERSATIONS.pop(oldest, None)
        _CONVERSATION_LAST_SEEN.pop(oldest, None)

    history = _CONVERSATIONS.get(key, [])
    messages = [{"role": "system", "content": system_prompt or PERSONA}]
    messages.extend({"role": item["role"], "content": item["content"]} for item in history)
    messages.append({"role": "user", "content": incoming_text[:MAX_MESSAGE_CHARS]})
    payload = {
        "model": model,
        "messages": messages,
        "temperature": settings.ai_temperature,
        "max_tokens": settings.ai_max_tokens,
        "response_format": {"type": "json_object"},
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "Accept": "application/json"}
    timeout = httpx.Timeout(connect=15.0, read=settings.ai_timeout_seconds, write=20.0, pool=15.0)
    content = ""
    reply = ""
    needs_owner = False
    # Some OpenAI-compatible providers occasionally return malformed JSON.
    # Retry once with the invalid answer as context and an explicit repair request.
    client = _get_http_client()
    for format_attempt in range(2):
        response = await _post_with_retries(
            client, f"{base_url}/chat/completions", headers, payload,
            label=f"{provider} chat", timeout=timeout,
        )
        if response.is_error:
            detail = response.text[:1000].replace(api_key, "[REDACTED]").replace("\\n", " ")
            raise RuntimeError(f"{provider} API HTTP {response.status_code}: {detail}")
        try:
            data = response.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"{provider} API returned invalid JSON") from exc
        choices = data.get("choices") if isinstance(data, dict) else None
        if not choices:
            raise RuntimeError(f"{provider} API returned no chat choice: {str(data)[:400]}")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError(f"{provider} API returned an empty text response")
        try:
            reply, needs_owner = _parse_reply(content)
            break
        except ValueError:
            if format_attempt == 1:
                log.exception("%s returned invalid reply JSON after repair attempt", provider)
                raise
            log.warning("%s returned malformed reply JSON; requesting one format-only retry", provider)
            payload["messages"].extend([
                {"role": "assistant", "content": content[:MAX_MESSAGE_CHARS]},
                {"role": "user", "content": (
                    "پاسخ قبلی قالب JSON معتبر نداشت. همان پاسخ را اصلاح کن و "
                    "فقط یک شیء JSON معتبر مطابق قالب درخواستی برگردان؛ دقیقاً "
                    "شامل reply (رشته) و needs_owner (بولی) باشد. هیچ متن یا "
                    "حصار Markdown بیرون JSON ننویس."
                )},
            ])
    if not needs_owner:
        _CONVERSATIONS[key] = _trim_history([
            *history,
            {"role": "user", "content": incoming_text[:MAX_MESSAGE_CHARS]},
            {"role": "assistant", "content": reply},
        ])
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
            client, url, headers, payload, label="Gemini vision",
            # Vision capacity spikes are common; allow a longer bounded recovery window.
            max_attempts=5,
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



async def _generate_nvidia_vision_reply(
    settings: Settings,
    image_bytes: bytes,
    mime_type: str,
    user_prompt: str,
) -> str:
    """Analyze an image with NVIDIA's hosted vision-language model."""
    import base64

    if not settings.nvidia_api_key:
        raise RuntimeError("NVIDIA_API_KEY is not configured")
    api_key = settings.nvidia_api_key.get_secret_value()
    image_data = base64.b64encode(image_bytes).decode("ascii")
    payload = {
        "model": settings.nvidia_vision_model,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_data}"}},
                {"type": "text", "text": (
                    "تو یک دستیار فارسی‌زبان هستی. تصویر را با دقت بررسی کن، فقط درباره چیزهایی "
                    "که واقعاً دیده می‌شوند حرف بزن، اگر مطمئن نیستی صریح بگو و هویت یا اطلاعات "
                    "حساس افراد را حدس نزن. پاسخ کوتاه، روشن و مفید بده.\\n\\n"
                    + user_prompt[:4000]
                )},
            ],
        }],
        "temperature": 0.2,
        "max_tokens": min(settings.ai_max_tokens, 2048),
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    timeout = httpx.Timeout(connect=15.0, read=settings.ai_timeout_seconds, write=30.0, pool=15.0)
    response = await _post_with_retries(
        _get_http_client(),
        f"{settings.nvidia_api_base_url.rstrip('/')}/chat/completions",
        headers,
        payload,
        label="NVIDIA vision",
        timeout=timeout,
        max_attempts=3,
    )
    if response.is_error:
        detail = response.text[:700].replace(api_key, "[REDACTED]").replace("\\n", " ")
        raise RuntimeError(f"NVIDIA vision API HTTP {response.status_code}: {detail}")
    try:
        data = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError("NVIDIA vision API returned invalid JSON") from exc
    choices = data.get("choices") if isinstance(data, dict) else None
    if not choices:
        raise RuntimeError(f"NVIDIA vision API returned no choice: {str(data)[:400]}")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        answer = " ".join(
            part.get("text", "").strip()
            for part in content if isinstance(part, dict) and part.get("text")
        ).strip()
    else:
        answer = content.strip() if isinstance(content, str) else ""
    if not answer:
        raise RuntimeError("NVIDIA vision API returned an empty response")
    return answer[:3500]


async def generate_vision_reply(settings: Settings, image_bytes: bytes, mime_type: str,
                                user_prompt: str = "این تصویر را بررسی کن و اگر لازم است درباره آن توضیح بده.") -> str:
    """Analyze images with NVIDIA VLM; image understanding is independent of Gemini."""
    if len(image_bytes) > 10 * 1024 * 1024:
        raise ValueError("Input image exceeds the 10 MB limit")
    return await _generate_nvidia_vision_reply(settings, image_bytes, mime_type, user_prompt)


async def generate_audio_transcription(settings: Settings, audio_bytes: bytes, mime_type: str) -> str:
    """Transcribe a short user-provided audio clip with Gemini."""
    import base64

    if len(audio_bytes) > 10 * 1024 * 1024:
        raise ValueError("Input audio exceeds the 10 MB limit")
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")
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
                {"text": (
                    "این فایل صوتی را به زبان اصلی، دقیق و بدون خلاصه‌سازی پیاده‌سازی کن. "
                    "فقط متن گفتار را بنویس؛ اگر بخشی واضح نیست آن را حدس نزن."
                )},
                {"inlineData": {
                    "mimeType": mime_type,
                    "data": base64.b64encode(audio_bytes).decode("ascii"),
                }},
            ],
        }],
    }
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    timeout = httpx.Timeout(connect=15.0, read=settings.ai_timeout_seconds, write=30.0, pool=15.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await _post_with_retries(client, url, headers, payload, label="Gemini audio")
        if response.is_error:
            detail = response.text[:700].replace(api_key, "[REDACTED]").replace("\\n", " ")
            raise RuntimeError(f"Gemini audio API HTTP {response.status_code}: {detail}")
    try:
        data = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError("Gemini audio API returned invalid JSON") from exc
    candidates = data.get("candidates") if isinstance(data, dict) else None
    if not candidates:
        raise RuntimeError("Gemini audio API returned no transcription candidate")
    content = (candidates[0].get("content") or {}) if isinstance(candidates[0], dict) else {}
    parts = content.get("parts") or []
    transcript = " ".join(
        part.get("text", "").strip()
        for part in parts
        if isinstance(part, dict) and part.get("text")
    ).strip()
    if not transcript:
        raise RuntimeError("Gemini audio API returned an empty transcription")
    return transcript[:3500]
