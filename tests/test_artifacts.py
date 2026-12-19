from core.artifacts import (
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
