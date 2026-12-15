"""Time-sliced runner for GitHub Actions' free hosted runners.

Each scheduled run keeps Telegram polling and broadcast processing active for
just under six hours, then exits cleanly. GitHub Actions is a best-effort hobby
runner, not a production hosting guarantee.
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
        done, _ = await asyncio.wait(
            tasks,
            timeout=5 * 60 * 60 + 50 * 60,
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in done:
            task.result()
        if done:
            raise RuntimeError("A bot runtime task stopped unexpectedly")
    finally:
        log.info("github_runner_stopping")
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
