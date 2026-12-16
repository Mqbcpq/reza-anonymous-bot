"""Supervised runner for GitHub Actions' time-limited hosted runners.

The supervisor restarts either process with bounded backoff if it exits or crashes.
GitHub Actions itself is still time-limited; this does not provide 24/7 hosting.
"""
import asyncio
import logging
from collections.abc import Awaitable, Callable

from apps.bot.main import run as run_bot
from apps.worker.broadcast import run as run_broadcast_worker

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("reza.github_runner")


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
            # Avoid logging exception messages that could contain private payloads.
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
        log.info("github_runner_started")
        # Leave a ten-minute shutdown margin before the GitHub job timeout.
        await asyncio.sleep(5 * 60 * 60 + 45 * 60)
    finally:
        log.info("github_runner_stopping")
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
