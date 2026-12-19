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
