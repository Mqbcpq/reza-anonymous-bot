"""Free single-service runner for the Telegram bot and broadcast worker.

Render free web services require an HTTP listener. This tiny health endpoint
allows Render to monitor the process while the bot and queue worker run in the
same free instance. It intentionally stores no request data.
"""
import asyncio
import json
import logging
import os

from apps.bot.main import run as run_bot
from apps.worker.broadcast import run as run_broadcast_worker

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("reza.service")


async def handle_health(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        request_line = await asyncio.wait_for(reader.readline(), timeout=5)
        parts = request_line.decode("latin-1", errors="replace").strip().split()
        path = parts[1].split("?", 1)[0] if len(parts) >= 2 else "/"
        while True:
            line = await asyncio.wait_for(reader.readline(), timeout=5)
            if line in (b"\r\n", b"\n", b""):
                break
        status = "200 OK" if path in ("/", "/health") else "404 Not Found"
        payload = json.dumps(
            {"service": "reza-anonymous-bot", "status": "ok" if status.startswith("200") else "not_found"}
        ).encode()
        headers = (
            f"HTTP/1.1 {status}\r\n"
            "Content-Type: application/json\r\n"
            f"Content-Length: {len(payload)}\r\n"
            "Connection: close\r\n\r\n"
        ).encode()
        writer.write(headers + payload)
        await writer.drain()
    except (asyncio.TimeoutError, ConnectionError, OSError):
        pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except (ConnectionError, OSError):
            pass


async def main() -> None:
    port = int(os.getenv("PORT", "10000"))
    server = await asyncio.start_server(handle_health, host="0.0.0.0", port=port)
    log.info("health_listener_started port=%s", port)
    tasks = [
        asyncio.create_task(run_bot(), name="telegram-bot"),
        asyncio.create_task(run_broadcast_worker(), name="broadcast-worker"),
    ]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        server.close()
        await server.wait_closed()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
