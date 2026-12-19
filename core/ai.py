import json
import logging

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
فقط متن پیام فعلی را دریافت می‌کنی و نباید وانمود کنی تاریخچه کامل گفتگو را می‌دانی.
خروجی فقط یک شیء JSON معتبر با دو کلید باشد: reply (رشته فارسی یا هم‌زبان فرستنده) و needs_owner (درست/نادرست). هیچ متن دیگری بیرون JSON ننویس.
"""

async def generate_reply(settings: Settings, incoming_text: str) -> tuple[str, bool]:
    if not settings.ai_api_key:
        raise RuntimeError("AI_API_KEY is not configured")
    url = settings.ai_api_base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.ai_api_key.get_secret_value()}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.ai_model,
        "temperature": 0.6,
        "messages": [
            {"role": "system", "content": PERSONA},
            {"role": "user", "content": incoming_text[:6000]},
        ],
    }
    async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
        response = await client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
    content = data["choices"][0]["message"]["content"]
    # NVIDIA's hosted catalog endpoint does not advertise structured-output support;
    # parse the JSON requested in the system prompt without response_format.
    content = content.strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    decoder = json.JSONDecoder()
    start = content.find("{")
    if start < 0:
        raise ValueError("AI provider did not return a JSON object")
    parsed, _ = decoder.raw_decode(content[start:])
    reply = str(parsed.get("reply", "")).strip()
    needs_owner = bool(parsed.get("needs_owner", False))
    if not reply:
        raise ValueError("AI provider returned an empty reply")
    return reply[:3500], needs_owner
