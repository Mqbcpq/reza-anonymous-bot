import base64
from io import BytesIO

import httpx
from aiogram.types import BufferedInputFile

IMAGE_TIMEOUT_SECONDS = 180


def is_image_request(text: str) -> bool:
    value = text.casefold()
    has_subject = any(word in value for word in ("عکس", "تصویر", "پوستر", "illustration", "image"))
    has_action = any(word in value for word in ("بساز", "بسازی", "تولید", "درست کن", "طراحی کن", "بکش", "generate", "create", "draw"))
    return has_subject and has_action


def is_image_edit_request(text: str) -> bool:
    value = text.casefold()
    return any(word in value for word in (
        "ویرایش", "ادیت", "تغییر", "عوض کن", "حذف کن", "اضافه کن",
        "پس‌زمینه", "پس زمینه", "لباس", "رنگش", "روشن‌تر", "تیره‌تر",
        "edit", "change", "remove", "add", "replace", "modify",
        "درست کن", "بهتر", "بهبود", "کیفیت", "شبیه", "استایل", "بک‌گراند",
        "بکگراند", "بساز", "بکن"
    ))


def is_file_request(text: str) -> bool:
    value = text.casefold()
    has_file = any(word in value for word in (
        "فایل", "پی‌دی‌اف", "pdf", "word", "ورد", "docx", "متن",
        "document", "html", "htm", "صفحه وب", "وب‌سایت", "وبسایت"
    ))
    has_action = any(word in value for word in (
        "بساز", "بسازی", "بده", "آماده", "تبدیل", "درست کن", "تهیه کن",
        "create", "make", "export", "طراحی کن"
    ))
    return has_file and has_action


def requested_file_name(text: str) -> str:
    value = text.casefold()
    if "html" in value or "صفحه وب" in value or "وب‌سایت" in value or "وبسایت" in value:
        return "index.html"
    if "docx" in value or "word" in value or "ورد" in value:
        return "document.docx"
    if "md" in value or "مارک‌داون" in value:
        return "document.md"
    return "document.txt"


def make_text_file(content: str, filename: str) -> BufferedInputFile:
    if filename.endswith(".docx"):
        try:
            from docx import Document
        except ImportError as exc:
            raise RuntimeError("DOCX support is not installed") from exc
        doc = Document()
        for paragraph in content.splitlines() or [content]:
            doc.add_paragraph(paragraph)
        stream = BytesIO()
        doc.save(stream)
        payload = stream.getvalue()
    else:
        # Keep HTML source intact; remove only a surrounding Markdown fence if present.
        if filename.endswith(".html"):
            content = content.strip()
            if content.startswith("```"):
                content = content.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        payload = content.encode("utf-8")
    return BufferedInputFile(payload, filename=filename)


async def generate_image(
    endpoint: str,
    api_key: str,
    prompt: str,
    image_bytes: bytes | None = None,
    mime_type: str = "image/jpeg",
) -> BufferedInputFile:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    payload = {
        "prompt": prompt[:10000],
        "steps": 4,
        "width": 1024,
        "height": 1024,
    }
    if image_bytes is not None:
        if len(image_bytes) > 10 * 1024 * 1024:
            raise ValueError("Input image exceeds the 10 MB limit")
        encoded = base64.b64encode(image_bytes).decode("ascii")
        payload["mode"] = "Image Editing"
        payload["image"] = [f"data:{mime_type};base64,{encoded}"]

    async with httpx.AsyncClient(timeout=httpx.Timeout(IMAGE_TIMEOUT_SECONDS)) as client:
        response = await client.post(endpoint, headers=headers, json=payload)
        if response.is_error:
            # Include NVIDIA's validation detail so future API schema errors are diagnosable.
            detail = response.text[:1200].replace(api_key, "[REDACTED]")
            raise RuntimeError(
                f"NVIDIA image API returned HTTP {response.status_code}: {detail}"
            )
        data = response.json()

    raw = None
    artifacts = data.get("artifacts") if isinstance(data, dict) else None
    if isinstance(artifacts, list) and artifacts and isinstance(artifacts[0], dict):
        encoded = artifacts[0].get("base64")
        if encoded:
            raw = base64.b64decode(encoded, validate=True)
        finish_reason = artifacts[0].get("finishReason")
        if finish_reason and finish_reason != "SUCCESS":
            raise RuntimeError(f"Image generation did not finish successfully: {finish_reason}")

    if raw is None:
        items = data.get("data") if isinstance(data, dict) else None
        if isinstance(items, list) and items and isinstance(items[0], dict):
            encoded = items[0].get("b64_json")
            if encoded:
                raw = base64.b64decode(encoded, validate=True)
            elif items[0].get("url"):
                async with httpx.AsyncClient(timeout=httpx.Timeout(IMAGE_TIMEOUT_SECONDS)) as client:
                    image_response = await client.get(items[0]["url"])
                    image_response.raise_for_status()
                    raw = image_response.content

    if not raw or len(raw) > 20 * 1024 * 1024:
        raise RuntimeError("Generated image was empty or exceeded the 20 MB limit")
    return BufferedInputFile(raw, filename="generated-image.jpg")


async def generate_gemini_image(
    api_key: str,
    model: str,
    prompt: str,
    image_bytes: bytes | None = None,
    mime_type: str = "image/jpeg",
) -> BufferedInputFile:
    """Generate or edit an image through the Gemini Developer API."""
    if image_bytes is not None and len(image_bytes) > 10 * 1024 * 1024:
        raise ValueError("Input image exceeds the 10 MB limit")

    parts = [{"text": prompt[:10000]}]
    if image_bytes is not None:
        parts.append({
            "inlineData": {
                "mimeType": mime_type,
                "data": base64.b64encode(image_bytes).decode("ascii"),
            }
        })

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + model
        + ":generateContent"
    )
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
    }

    async with httpx.AsyncClient(timeout=httpx.Timeout(IMAGE_TIMEOUT_SECONDS)) as client:
        response = await client.post(url, headers=headers, json=payload)
        if response.is_error:
            detail = response.text[:1200].replace(api_key, "[REDACTED]").replace("\\n", " ")
            raise RuntimeError(
                f"Gemini image API returned HTTP {response.status_code}: {detail}"
            )
        data = response.json()

    candidates = data.get("candidates") if isinstance(data, dict) else None
    if not candidates:
        feedback = data.get("promptFeedback") if isinstance(data, dict) else None
        raise RuntimeError(f"Gemini returned no image candidate: {str(feedback or data)[:500]}")

    candidate = candidates[0] if isinstance(candidates[0], dict) else {}
    content = candidate.get("content") or {}
    response_parts = content.get("parts") or []
    raw = None
    output_mime = "image/png"
    for part in response_parts:
        inline = part.get("inlineData") or part.get("inline_data")
        if isinstance(inline, dict) and inline.get("data"):
            raw = base64.b64decode(inline["data"], validate=True)
            output_mime = inline.get("mimeType") or inline.get("mime_type") or output_mime
            break

    if not raw:
        text_parts = [p.get("text", "") for p in response_parts if isinstance(p, dict)]
        explanation = " ".join(t for t in text_parts if t).strip()
        reason = candidate.get("finishReason") or candidate.get("finish_reason") or "unknown"
        raise RuntimeError(
            f"Gemini did not return an image (finish reason: {reason}). "
            f"{explanation[:400]}"
        )
    if len(raw) > 20 * 1024 * 1024:
        raise RuntimeError("Generated image exceeded the 20 MB limit")

    extension = "jpg" if "jpeg" in output_mime else "webp" if "webp" in output_mime else "png"
    return BufferedInputFile(raw, filename=f"gemini-image.{extension}")


async def generate_image_with_fallback(
    settings,
    prompt: str,
    image_bytes: bytes | None = None,
    mime_type: str = "image/jpeg",
) -> BufferedInputFile:
    """Try Gemini first, then use the configured NVIDIA image endpoint as fallback."""
    failures = []
    if settings.gemini_api_key:
        try:
            return await generate_gemini_image(
                settings.gemini_api_key.get_secret_value(),
                settings.gemini_image_model,
                prompt,
                image_bytes=image_bytes,
                mime_type=mime_type,
            )
        except Exception as exc:
            failures.append(f"Gemini: {type(exc).__name__}: {str(exc)[:350]}")
            import logging
            logging.getLogger("reza.images").warning("Gemini image request failed; trying NVIDIA fallback")

    nvidia_key = settings.image_api_key or settings.ai_api_key
    if nvidia_key:
        try:
            return await generate_image(
                settings.image_api_url,
                nvidia_key.get_secret_value(),
                prompt,
                image_bytes=image_bytes,
                mime_type=mime_type,
            )
        except Exception as exc:
            failures.append(f"NVIDIA: {type(exc).__name__}: {str(exc)[:350]}")

    if not failures:
        raise RuntimeError("No image-generation API key is configured")
    raise RuntimeError("Image generation failed. " + " | ".join(failures))
