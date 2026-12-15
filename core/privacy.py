from cryptography.fernet import Fernet, InvalidToken
from core.config import Settings


class RouteCipher:
    def __init__(self, settings: Settings):
        self._fernet = Fernet(settings.encryption_key.get_secret_value().encode())

    def encrypt_user_id(self, user_id: int) -> str:
        return self._fernet.encrypt(str(user_id).encode()).decode()

    def decrypt_user_id(self, token: str) -> int:
        try:
            return int(self._fernet.decrypt(token.encode()).decode())
        except (InvalidToken, ValueError) as exc:
            raise ValueError("Invalid or expired reply route") from exc
