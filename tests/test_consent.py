import pytest

from core.consent import parse_consent_callback


@pytest.mark.parametrize(
    "data,expected",
    [
        ("consent:anonymous:on", ("anonymous", "on")),
        ("consent:anonymous:off", ("anonymous", "off")),
        ("consent:broadcast:on", ("broadcast", "on")),
        ("consent:broadcast:off", ("broadcast", "off")),
    ],
)
def test_parse_valid_consent_callbacks(data, expected):
    assert parse_consent_callback(data) == expected


@pytest.mark.parametrize(
    "data",
    [None, "", "consent:admin:on", "consent:anonymous:yes",
     "consent:anonymous:on:extra", "wrong:anonymous:on"],
)
def test_reject_invalid_consent_callbacks(data):
    assert parse_consent_callback(data) is None
