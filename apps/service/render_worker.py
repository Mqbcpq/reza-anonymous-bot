"""Long-running supervisor for the Render background worker."""
import asyncio
import logging
from collections.abc import Awaitable, Callable

from apps.bot.main import run as run_bot
from apps.worker.broadcast import run as run_broadcast_worker

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("reza.render_worker")


async def supervise(name: str, target: Callable[[], Awaitable[None]]) -> None:
    delay = 5
    while True:
        try:
            log.info("%s_starting", name)
            await target()
            log.warning("%s_exited_unexpectedly", name)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Do not log exception messages that might contain private payloads.
            log.error("%s_crashed error_type=%s", name, type(exc).__name__)
        log.warning("%s_restart_in_seconds=%s", name, delay)
        await asyncio.sleep(delay)
        delay = min(delay * 2, 60)


async def main() -> None:
    tasks = [
        asyncio.create_task(supervise("telegram_bot", run_bot), name="telegram-bot-supervisor"),
        asyncio.create_task(
            supervise("broadcast_worker", run_broadcast_worker),
            name="broadcast-worker-supervisor",
        ),
    ]
    try:
        log.info("render_worker_started")
        await asyncio.gather(*tasks)
    finally:
        log.info("render_worker_stopping")
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
