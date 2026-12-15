import base64
import hashlib
import hmac

from cryptography.fernet import Fernet, InvalidToken
from core.config import Settings


class RouteCipher:
    def __init__(self, settings: Settings):
        raw_key = settings.encryption_key.get_secret_value().encode()
        self._fernet = Fernet(raw_key)
        self._fingerprint_key = hashlib.sha256(raw_key + b":rate-limit-fingerprint").digest()

    def encrypt_user_id(self, user_id: int) -> str:
        return self._fernet.encrypt(str(user_id).encode()).decode()

    def decrypt_user_id(self, token: str) -> int:
        try:
            return int(self._fernet.decrypt(token.encode()).decode())
        except (InvalidToken, ValueError) as exc:
            raise ValueError("Invalid or expired reply route") from exc

    def fingerprint(self, user_id: int) -> str:
        return hmac.new(
            self._fingerprint_key, str(user_id).encode(), hashlib.sha256
        ).hexdigest()
