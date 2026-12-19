import pytest

from core.ai import _parse_reply


@pytest.mark.parametrize(
    "content",
    [
        "پاسخ ساده بدون JSON",
        'پاسخ نهایی: {"reply":"سلام","needs_owner":false}',
        '{"reply":"سلام","needs_owner":"false"}',
        '{"reply":"","needs_owner":false}',
        '{"reply":"سلام","needs_owner":false} متن اضافه',
    ],
)
def test_malformed_or_unrouted_model_output_fails_closed(content):
    with pytest.raises(ValueError):
        _parse_reply(content)


def test_valid_owner_escalation_is_preserved():
    assert _parse_reply('{"reply":"نیاز به بررسی مدیر","needs_owner":true}') == (
        "نیاز به بررسی مدیر",
        True,
    )
