import base64
import re
from io import BytesIO
from urllib.parse import urlparse

import httpx
from aiogram.types import BufferedInputFile

IMAGE_TIMEOUT_SECONDS = 180


def is_image_request(text: str) -> bool:
    value = text.casefold()
    has_subject = any(word in value for word in ("عکس", "تصویر", "پوستر", "illustration", "image"))
    has_action = any(word in value for word in ("بساز", "بسازی", "تولید", "درست کن", "طراحی کن", "بکش", "generate", "create", "draw"))
    return has_subject and has_action


def is_file_request(text: str) -> bool:
    value = text.casefold()
    has_file = any(word in value for word in ("فایل", "پی‌دی‌اف", "pdf", "word", "ورد", "docx", "متن", "document"))
    has_action = any(word in value for word in ("بساز", "بسازی", "بده", "آماده", "تبدیل", "درست کن", "تهیه کن", "create", "make", "export"))
    return has_file and has_action


def requested_file_name(text: str) -> str:
    value = text.casefold()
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
        payload = content.encode("utf-8")
    return BufferedInputFile(payload, filename=filename)


async def generate_image(
    endpoint: str,
    api_key: str,
    model: str,
    prompt: str,
) -> BufferedInputFile:
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "prompt": prompt[:4000],
        "n": 1,
        "response_format": "b64_json",
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(IMAGE_TIMEOUT_SECONDS)) as client:
        response = await client.post(endpoint, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
        image_data = data.get("data") if isinstance(data, dict) else None
        if not image_data or not isinstance(image_data, list):
            raise RuntimeError("Image provider returned no image data")
        first = image_data[0]
        if isinstance(first, dict) and first.get("b64_json"):
            raw = base64.b64decode(first["b64_json"], validate=True)
        elif isinstance(first, dict) and first.get("url"):
            image_response = await client.get(first["url"])
            image_response.raise_for_status()
            raw = image_response.content
        else:
            raise RuntimeError("Image provider response had no supported image payload")
    if not raw or len(raw) > 20 * 1024 * 1024:
        raise RuntimeError("Generated image was empty or exceeded the 20 MB limit")
    return BufferedInputFile(raw, filename="generated-image.png")
