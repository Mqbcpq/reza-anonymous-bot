import base64
from io import BytesIO
from pathlib import Path

import httpx
from aiogram.types import BufferedInputFile

IMAGE_TIMEOUT_SECONDS = 180
MAX_DOCUMENT_SIZE_BYTES = 150 * 1024 * 1024
MAX_DOCX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024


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


async def generate_image_with_gemini(settings, prompt: str, image_bytes: bytes | None = None,
                                    mime_type: str = "image/jpeg") -> BufferedInputFile:
    """Generate or edit images through Gemini only."""
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")
    return await generate_gemini_image(
        settings.gemini_api_key.get_secret_value(), settings.gemini_image_model,
        prompt, image_bytes=image_bytes, mime_type=mime_type,
    )


def extract_document_text(payload: bytes, filename: str, max_chars: int = 20000) -> str:
    """Extract readable text from common user documents for AI processing."""
    if len(payload) > MAX_DOCUMENT_SIZE_BYTES:
        raise ValueError("حجم فایل از سقف ۱۵۰ مگابایت بیشتر است.")
    name = filename.casefold()
    stream = BytesIO(payload)
    if name.endswith(".docx"):
        from docx import Document
        document = Document(stream)
        text = "\n".join(p.text for p in document.paragraphs)
        for table in document.tables:
            for row in table.rows:
                text += "\n" + " | ".join(cell.text for cell in row.cells)
    elif name.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(stream)
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    elif name.endswith((".txt", ".md", ".csv", ".json", ".log", ".xml", ".html", ".htm")):
        text = payload.decode("utf-8-sig", errors="replace")
    else:
        raise ValueError("فعلاً پردازش فایل‌های TXT، MD، CSV، JSON، LOG، XML، HTML، DOCX و PDF پشتیبانی می‌شود.")
    text = text.strip()
    if not text:
        raise ValueError("متن قابل‌خواندن در فایل پیدا نشد.")
    return text[:max_chars]



def extract_document_text_from_path(
    path: str | Path, filename: str, max_chars: int = 20000
) -> str:
    """Extract bounded text from a downloaded file without loading the file into RAM."""
    file_path = Path(path)
    size = file_path.stat().st_size
    if size > MAX_DOCUMENT_SIZE_BYTES:
        raise ValueError("حجم فایل از سقف ۱۵۰ مگابایت بیشتر است.")

    name = filename.casefold()
    parts: list[str] = []
    remaining = max_chars

    def add_text(value: str) -> None:
        nonlocal remaining
        if remaining <= 0 or not value:
            return
        value = value.strip()
        if not value:
            return
        piece = value[:remaining]
        parts.append(piece)
        remaining -= len(piece) + 1

    if name.endswith(".docx"):
        import zipfile

        try:
            with zipfile.ZipFile(file_path) as archive:
                entries = archive.infolist()
                expanded_size = sum(entry.file_size for entry in entries)
                if expanded_size > MAX_DOCX_UNCOMPRESSED_BYTES:
                    raise ValueError("حجم بازشده فایل Word بیش از حد مجاز است.")
                for entry in entries:
                    if entry.file_size > 0 and (
                        entry.compress_size == 0
                        or entry.file_size / entry.compress_size > 200
                    ):
                        raise ValueError("ساختار فشرده‌سازی فایل Word ایمن نیست.")
        except zipfile.BadZipFile as exc:
            raise ValueError("فایل Word معتبر نیست.") from exc

        from docx import Document

        document = Document(str(file_path))
        for paragraph in document.paragraphs:
            add_text(paragraph.text)
            if remaining <= 0:
                break
        if remaining > 0:
            for table in document.tables:
                for row in table.rows:
                    add_text(" | ".join(cell.text for cell in row.cells))
                    if remaining <= 0:
                        break
                if remaining <= 0:
                    break
    elif name.endswith(".pdf"):
        from pypdf import PdfReader

        reader = PdfReader(str(file_path), strict=False)
        for page in reader.pages:
            add_text(page.extract_text() or "")
            if remaining <= 0:
                break
    elif name.endswith((".txt", ".md", ".csv", ".json", ".log", ".xml", ".html", ".htm")):
        with file_path.open("r", encoding="utf-8-sig", errors="replace") as stream:
            add_text(stream.read(max_chars))
    else:
        raise ValueError(
            "فعلاً پردازش فایل‌های TXT، MD، CSV، JSON، LOG، XML، HTML، DOCX و PDF پشتیبانی می‌شود."
        )

    extracted = "\n".join(parts).strip()
    if not extracted:
        raise ValueError("متن قابل‌خواندن در فایل پیدا نشد.")
    return extracted
