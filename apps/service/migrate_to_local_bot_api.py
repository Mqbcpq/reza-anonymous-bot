"""One-time migration helper for switching from Telegram's hosted API to a local Bot API."""
import asyncio
import os

import httpx


async def main() -> None:
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("BOT_TOKEN is required.")
    if os.environ.get("CONFIRM_TELEGRAM_LOGOUT") != "YES":
        raise SystemExit(
            "This logs the bot out from Telegram's hosted Bot API. "
            "Set CONFIRM_TELEGRAM_LOGOUT=YES only when ready to migrate."
        )

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(f"https://api.telegram.org/bot{token}/logOut")
            response.raise_for_status()
            result = response.json()
    except httpx.HTTPError as exc:
        raise SystemExit(f"Telegram logout request failed ({type(exc).__name__}).") from None

    if not result.get("ok"):
        raise SystemExit("Telegram rejected logOut: " + str(result.get("description", "unknown error")))
    print("Telegram hosted API logout succeeded. Start/restart the bot using TELEGRAM_API_BASE_URL.")


if __name__ == "__main__":
    asyncio.run(main())
