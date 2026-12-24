"""Daily group activity report sender; invoked by the scheduled GitHub Actions workflow."""
import asyncio
import logging

from aiogram import Bot

from core.config import Settings
from core.db import Database

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("reza.group_reports")


async def run() -> None:
    settings = Settings()
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is required")
    db = Database(settings)
    await db.connect()
    bot = Bot(settings.bot_token.get_secret_value())
    try:
        rows = await db.require_pool().fetch(
            """SELECT g.chat_id, g.title,
               COALESCE(sum(e.event_count) FILTER (WHERE e.event_type='message'),0) AS messages,
               COALESCE(sum(e.event_count) FILTER (WHERE e.event_type='ai_reply'),0) AS ai_replies,
               COALESCE(sum(e.event_count) FILTER (WHERE e.event_type='warning'),0) AS warnings,
               COALESCE(sum(e.event_count) FILTER (WHERE e.event_type='malicious_link_removed'),0) AS links
               FROM bot_groups g LEFT JOIN bot_group_events e
                 ON e.chat_id=g.chat_id AND e.event_date=CURRENT_DATE
               WHERE COALESCE((g.feature_flags->>'daily_report')::boolean,false)=true
               GROUP BY g.chat_id,g.title"""
        )
        for row in rows:
            try:
                await bot.send_message(
                    int(row["chat_id"]),
                    f"📊 گزارش روزانه {row['title'] or 'گروه'}\n"
                    f"پیام‌ها: {row['messages']}\nپاسخ‌های AI: {row['ai_replies']}\n"
                    f"اخطارها: {row['warnings']}\nلینک‌های مخرب حذف‌شده: {row['links']}"
                )
            except Exception:
                log.exception("group_daily_report_failed chat_id=%s", row["chat_id"])
    finally:
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(run())
