import pytest

from core.artifacts import (
    MAX_DOCUMENT_SIZE_BYTES,
    extract_document_text_from_path,
    is_file_request,
    is_image_edit_request,
    is_image_request,
    requested_file_name,
)


def test_persian_image_generation_request_is_detected():
    assert is_image_request("یه عکس برام بساز که خورشید در حال غروب کردنه")


def test_image_description_is_not_mistaken_for_generation():
    assert not is_image_request("این عکس چه چیزی را نشان می‌دهد؟")


def test_image_edit_request_is_detected():
    assert is_image_edit_request("این عکس رو طبیعی‌تر ویرایش کن")


def test_html_file_request_uses_html_extension():
    prompt = "یک صفحه وب HTML برام بساز"
    assert is_file_request(prompt)
    assert requested_file_name(prompt) == "index.html"


def test_docx_file_request_uses_docx_extension():
    prompt = "یک فایل Word آماده کن"
    assert is_file_request(prompt)
    assert requested_file_name(prompt) == "document.docx"



def test_large_text_document_is_extracted_with_a_bounded_character_count(tmp_path):
    source = tmp_path / "large.txt"
    source.write_text("x" * 25000, encoding="utf-8")

    extracted = extract_document_text_from_path(source, "large.txt")

    assert len(extracted) == 20000


def test_document_over_150_mb_is_rejected_before_parsing(tmp_path):
    source = tmp_path / "oversized.txt"
    with source.open("wb") as stream:
        stream.truncate(MAX_DOCUMENT_SIZE_BYTES + 1)

    with pytest.raises(ValueError, match="۱۵۰ مگابایت"):
        extract_document_text_from_path(source, "oversized.txt")
