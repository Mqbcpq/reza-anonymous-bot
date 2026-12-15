from typing import Literal

ConsentKind = Literal["anonymous", "broadcast"]
ConsentState = Literal["on", "off"]


def parse_consent_callback(data: str | None) -> tuple[ConsentKind, ConsentState] | None:
    if not data:
        return None
    parts = data.split(":")
    if len(parts) != 3 or parts[0] != "consent":
        return None
    kind, state = parts[1], parts[2]
    if kind not in {"anonymous", "broadcast"} or state not in {"on", "off"}:
        return None
    return kind, state  # type: ignore[return-value]
