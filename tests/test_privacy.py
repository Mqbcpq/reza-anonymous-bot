import base64

from pydantic import SecretStr

from core.config import Settings
from core.privacy import RouteCipher


def make_cipher() -> RouteCipher:
    key = base64.urlsafe_b64encode(b"0123456789abcdef0123456789abcdef")
    settings = Settings(
        bot_token=SecretStr("123456:TEST_TOKEN"),
        database_url=SecretStr("postgresql://user:pass@localhost/db"),
        encryption_key=SecretStr(key.decode()),
        admin_id=1,
    )
    return RouteCipher(settings)


def test_route_encryption_round_trip():
    cipher = make_cipher()
    encrypted = cipher.encrypt_user_id(123456789)
    assert encrypted != "123456789"
    assert cipher.decrypt_user_id(encrypted) == 123456789


def test_fingerprint_is_stable_but_not_raw_identifier():
    cipher = make_cipher()
    fingerprint = cipher.fingerprint(123456789)
    assert fingerprint == cipher.fingerprint(123456789)
    assert fingerprint != "123456789"
    assert len(fingerprint) == 64
    assert cipher.fingerprint(123456789) != cipher.fingerprint(123456788)
