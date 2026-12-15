"""Time-sliced runner for GitHub Actions' free hosted runners.

The public repository can use standard GitHub-hosted runners without consuming
private-repository included minutes. Each scheduled run keeps Telegram polling
and broadcast processing active for just under six hours, then exits cleanly.
"""
import asyncio
import logging

from apps.bot.main import run as run_bot
from apps.worker.broadcast import run as run_broadcast_worker

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("reza.github_runner")


async def main() -> None:
    tasks = [
        asyncio.create_task(run_bot(), name="telegram-bot"),
        asyncio.create_task(run_broadcast_worker(), name="broadcast-worker"),
    ]
    try:
        log.info("github_runner_started")
        await asyncio.sleep(5 * 60 * 60 + 50 * 60)
    finally:
        log.info("github_runner_stopping")
        for task in tasks:
            if not task.done():
                task.cancel()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for result in results:
            if isinstance(result, Exception) and not isinstance(result, asyncio.CancelledError):
                log.error("runner_task_failed error_type=%s", type(result).__name__)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
