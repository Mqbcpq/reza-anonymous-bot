import asyncio
import logging

import asyncpg
from aiogram import Bot
from pydantic import ValidationError

from core.config import Settings

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("reza.broadcast")


async def notify_admins(pool: asyncpg.Pool, bot: Bot, event_type: str, summary: str) -> None:
    admins = await pool.fetch(
        "SELECT telegram_user_id FROM admin_accounts WHERE active=TRUE"
    )
    for admin in admins:
        admin_id = int(admin["telegram_user_id"])
        await pool.execute(
            """INSERT INTO admin_notifications(admin_user_id,notification_type,summary)
               VALUES($1,$2,$3)""",
            admin_id, event_type[:40], summary[:240],
        )
        try:
            await bot.send_message(admin_id, "⚠️ " + summary[:200])
        except Exception as exc:
            log.warning("admin_alert_delivery_failed error_type=%s", type(exc).__name__)


async def claim_one(pool: asyncpg.Pool):
    async with pool.acquire() as conn:
        async with conn.transaction():
            job = await conn.fetchrow(
                """SELECT id, channel_id, source_message_id
                   FROM broadcast_jobs
                   WHERE status='queued'
                      OR (status='processing' AND updated_at < now() - interval '5 minutes')
                   ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1"""
            )
            if not job:
                return None
            await conn.execute(
                "UPDATE broadcast_jobs SET status='processing', updated_at=now() WHERE id=$1",
                job["id"],
            )
            await conn.execute(
                """INSERT INTO broadcast_deliveries(job_id, recipient_user_id)
                   SELECT $1, u.user_id
                   FROM app_users u
                   LEFT JOIN user_preferences p ON p.user_id=u.user_id
                   WHERE COALESCE(p.announcement_opt_out, FALSE)=FALSE
                   ON CONFLICT(job_id, recipient_user_id) DO NOTHING""",
                job["id"],
            )
            return dict(job)


async def deliver_batch(pool: asyncpg.Pool, bot: Bot, batch_size: int = 15) -> bool:
    rows = await pool.fetch(
        """SELECT d.id, d.job_id, d.recipient_user_id, j.channel_id, j.source_message_id
           FROM broadcast_deliveries d
           JOIN broadcast_jobs j ON j.id=d.job_id
           WHERE d.status='queued' AND j.status='processing'
           ORDER BY d.id LIMIT $1""",
        batch_size,
    )
    if not rows:
        await pool.execute(
            """UPDATE broadcast_jobs j
               SET status=CASE WHEN EXISTS (
                   SELECT 1 FROM broadcast_deliveries d
                   WHERE d.job_id=j.id AND d.status='failed'
               ) THEN 'failed' ELSE 'sent' END
               WHERE j.status='processing'
               AND NOT EXISTS (
                 SELECT 1 FROM broadcast_deliveries d
                 WHERE d.job_id=j.id AND d.status='queued'
               )"""
        )
        return False

    for row in rows:
        opted_out = await pool.fetchval(
            "SELECT announcement_opt_out FROM user_preferences WHERE user_id=$1",
            row["recipient_user_id"],
        )
        if bool(opted_out):
            await pool.execute(
                """UPDATE broadcast_deliveries SET status='skipped',
                   last_error_code='user_opted_out',updated_at=now() WHERE id=$1""",
                row["id"],
            )
            continue
        try:
            # Deliver announcements only while the user remains opted in.
            await bot.copy_message(
                chat_id=row["recipient_user_id"],
                from_chat_id=row["channel_id"],
                message_id=row["source_message_id"],
            )
            await pool.execute(
                """UPDATE broadcast_deliveries
                   SET status='sent', attempts=attempts+1, updated_at=now()
                   WHERE id=$1""",
                row["id"],
            )
            await pool.execute(
                """INSERT INTO notification_outbox(user_id,notification_type,payload,idempotency_key,status)
                   VALUES($1,'announcement_delivered',jsonb_build_object('job_id',$2),
                          'broadcast:' || $2::text || ':' || $1::text,'sent')
                   ON CONFLICT(idempotency_key) DO NOTHING""",
                row["recipient_user_id"], row["job_id"],
            )
        except Exception as exc:
            # Keep only the exception class, never message text or Telegram payloads.
            code = type(exc).__name__[:40]
            await pool.execute(
                """UPDATE broadcast_deliveries
                   SET attempts=attempts+1,
                       status=CASE WHEN attempts+1 >= 5 THEN 'failed' ELSE 'queued' END,
                       last_error_code=$2, updated_at=now()
                   WHERE id=$1""",
                row["id"], code,
            )
            attempts = await pool.fetchval("SELECT attempts FROM broadcast_deliveries WHERE id=$1", row["id"])
            if int(attempts or 0) >= 5:
                await notify_admins(pool, bot, "broadcast_delivery_failed",
                                    "ارسال یک اطلاعیه پس از چند تلاش ناموفق شد.")
            log.warning("broadcast_delivery_failed error_type=%s", code)
        await asyncio.sleep(1.1)
    return True


async def dispatch_due_announcements(pool: asyncpg.Pool, limit: int = 20) -> int:
    """Move due scheduled announcements into the existing idempotent broadcast queue."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            rows = await conn.fetch(
                """SELECT id,source_chat_id,source_message_id
                   FROM scheduled_announcements
                   WHERE status='queued' AND scheduled_at <= now()
                   ORDER BY scheduled_at FOR UPDATE SKIP LOCKED LIMIT $1""",
                limit,
            )
            for row in rows:
                await conn.execute(
                    """INSERT INTO broadcast_jobs(channel_id,source_message_id)
                       VALUES($1,$2) ON CONFLICT(channel_id,source_message_id) DO NOTHING""",
                    row["source_chat_id"], row["source_message_id"],
                )
                job_id = await conn.fetchval(
                    "SELECT id FROM broadcast_jobs WHERE channel_id=$1 AND source_message_id=$2",
                    row["source_chat_id"], row["source_message_id"],
                )
                await conn.execute(
                    """UPDATE scheduled_announcements
                       SET status='processing', broadcast_job_id=$2 WHERE id=$1""",
                    row["id"], job_id,
                )
            return len(rows)


async def sync_scheduled_announcements(pool: asyncpg.Pool) -> None:
    await pool.execute(
        """UPDATE scheduled_announcements s
           SET status=CASE WHEN j.status='sent' THEN 'sent'
                           WHEN j.status='failed' THEN 'failed'
                           ELSE s.status END,
               sent_at=CASE WHEN j.status='sent' THEN COALESCE(s.sent_at,now()) ELSE s.sent_at END
           FROM broadcast_jobs j
           WHERE s.broadcast_job_id=j.id AND s.status='processing'
             AND j.status IN ('sent','failed')"""
    )


async def send_unanswered_reminders(pool: asyncpg.Pool, bot: Bot, limit: int = 20) -> int:
    rows = await pool.fetch(
        """SELECT id,public_ref FROM conversations
           WHERE status='open' AND last_message_at <= now()-interval '24 hours'
             AND (last_reminder_at IS NULL OR last_reminder_at <= now()-interval '24 hours')
           ORDER BY last_message_at LIMIT $1""",
        limit,
    )
    sent = 0
    for row in rows:
        async with pool.acquire() as conn:
            async with conn.transaction():
                claimed = await conn.fetchrow(
                    """UPDATE conversations SET last_reminder_at=now()
                       WHERE id=$1 AND status='open'
                         AND (last_reminder_at IS NULL OR last_reminder_at <= now()-interval '24 hours')
                       RETURNING id""",
                    row["id"],
                )
                if claimed is None:
                    continue
                inserted = await conn.fetchrow(
                    """INSERT INTO unanswered_reminders(conversation_id)
                       VALUES($1) ON CONFLICT(conversation_id,reminder_day) DO NOTHING
                       RETURNING id""",
                    row["id"],
                )
                if inserted is None:
                    continue
        await notify_admins(
            pool, bot, "unanswered_ticket_reminder",
            f"درخواست پشتیبانی {row['public_ref']} بیش از ۲۴ ساعت بدون پاسخ مانده است.",
        )
        sent += 1
    return sent


async def claim_poll_one(pool: asyncpg.Pool):
    async with pool.acquire() as conn:
        async with conn.transaction():
            job = await conn.fetchrow(
                """SELECT id FROM poll_jobs
                   WHERE status='queued'
                      OR (status='processing' AND updated_at < now()-interval '5 minutes')
                   ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1"""
            )
            if not job:
                return None
            await conn.execute(
                "UPDATE poll_jobs SET status='processing',updated_at=now() WHERE id=$1",
                job["id"],
            )
            await conn.execute(
                """INSERT INTO poll_deliveries(poll_job_id,recipient_user_id)
                   SELECT $1,u.user_id FROM app_users u
                   LEFT JOIN user_preferences p ON p.user_id=u.user_id
                   WHERE COALESCE(p.announcement_opt_out,FALSE)=FALSE
                   ON CONFLICT(poll_job_id,recipient_user_id) DO NOTHING""",
                job["id"],
            )
            return int(job["id"])


async def deliver_poll_batch(pool: asyncpg.Pool, bot: Bot, batch_size: int = 10) -> bool:
    import json
    rows = await pool.fetch(
        """SELECT d.id,d.poll_job_id,d.recipient_user_id,p.question,p.options,p.is_anonymous
           FROM poll_deliveries d JOIN poll_jobs p ON p.id=d.poll_job_id
           WHERE d.status='queued' AND p.status='processing'
           ORDER BY d.id LIMIT $1""",
        batch_size,
    )
    if not rows:
        await pool.execute(
            """UPDATE poll_jobs p
               SET status=CASE WHEN EXISTS(
                   SELECT 1 FROM poll_deliveries d WHERE d.poll_job_id=p.id AND d.status='failed'
               ) THEN 'failed' ELSE 'sent' END,
               sent_at=CASE WHEN NOT EXISTS(
                   SELECT 1 FROM poll_deliveries d WHERE d.poll_job_id=p.id AND d.status='queued'
               ) THEN now() ELSE sent_at END,
               updated_at=now()
               WHERE p.status='processing'
               AND NOT EXISTS(
                   SELECT 1 FROM poll_deliveries d WHERE d.poll_job_id=p.id AND d.status='queued'
               )"""
        )
        return False

    for row in rows:
        opted_out = await pool.fetchval(
            "SELECT announcement_opt_out FROM user_preferences WHERE user_id=$1",
            row["recipient_user_id"],
        )
        if bool(opted_out):
            await pool.execute(
                """UPDATE poll_deliveries SET status='skipped',
                   last_error_code='user_opted_out',updated_at=now() WHERE id=$1""",
                row["id"],
            )
            continue
        try:
            options = row["options"]
            if isinstance(options, str):
                options = json.loads(options)
            sent = await bot.send_poll(
                chat_id=row["recipient_user_id"],
                question=row["question"],
                options=options,
                is_anonymous=bool(row["is_anonymous"]),
                allows_multiple_answers=False,
            )
            await pool.execute(
                """UPDATE poll_deliveries SET status='sent',telegram_poll_id=$2,
                   attempts=attempts+1,updated_at=now() WHERE id=$1""",
                row["id"], sent.poll.id,
            )
            await pool.execute(
                """INSERT INTO notification_outbox(user_id,notification_type,payload,idempotency_key,status)
                   VALUES($1,'poll_delivered',jsonb_build_object('poll_job_id',$2),
                          'poll:' || $2::text || ':' || $1::text,'sent')
                   ON CONFLICT(idempotency_key) DO NOTHING""",
                row["recipient_user_id"], row["poll_job_id"],
            )
        except Exception as exc:
            code = type(exc).__name__[:40]
            await pool.execute(
                """UPDATE poll_deliveries SET attempts=attempts+1,
                   status=CASE WHEN attempts+1>=5 THEN 'failed' ELSE 'queued' END,
                   last_error_code=$2,updated_at=now() WHERE id=$1""",
                row["id"], code,
            )
            attempts = await pool.fetchval("SELECT attempts FROM poll_deliveries WHERE id=$1", row["id"])
            if int(attempts or 0) >= 5:
                await notify_admins(pool, bot, "poll_delivery_failed",
                                    "ارسال یک نظرسنجی پس از چند تلاش ناموفق شد.")
            log.warning("poll_delivery_failed error_type=%s", code)
        await asyncio.sleep(1.1)
    return True


async def run() -> None:
    settings = Settings()
    if settings.bot_token is None:
        raise RuntimeError("BOT_TOKEN is required to run the broadcast worker")
    pool = await asyncpg.create_pool(
        settings.database_url.get_secret_value(),
        min_size=1, max_size=4, command_timeout=20, ssl="require",
    )
    bot = Bot(settings.bot_token.get_secret_value())
    last_cleanup = 0.0
    last_retention_cleanup = 0.0
    last_schedule_dispatch = 0.0
    last_reminder_dispatch = 0.0
    try:
        while True:
            try:
                now = asyncio.get_running_loop().time()
                if settings.staging_mode:
                    await pool.execute(
                        """INSERT INTO worker_heartbeats(worker_name,last_seen_at,details)
                           VALUES('broadcast',now(),'{"staging_mode":true}'::jsonb)
                           ON CONFLICT(worker_name) DO UPDATE SET last_seen_at=now(),details=EXCLUDED.details"""
                    )
                    await asyncio.sleep(5)
                    continue
                if now - last_cleanup >= 60:
                    await pool.execute("DELETE FROM reply_routes_v3 WHERE expires_at <= now()")
                    await pool.execute("DELETE FROM reply_routes_v2 WHERE expires_at <= now()")
                    await pool.execute("DELETE FROM pending_recipients WHERE expires_at <= now()")
                    last_cleanup = now
                if now - last_retention_cleanup >= 3600:
                    await pool.execute("DELETE FROM rate_limit_events WHERE created_at < now()-interval '7 days'")
                    await pool.execute("DELETE FROM message_events WHERE created_at < now()-interval '90 days'")
                    await pool.execute("DELETE FROM notification_outbox WHERE created_at < now()-interval '180 days'")
                    await pool.execute("DELETE FROM admin_notifications WHERE created_at < now()-interval '180 days'")
                    await pool.execute("DELETE FROM unanswered_reminders WHERE sent_at < now()-interval '180 days'")
                    await pool.execute("DELETE FROM conversation_events WHERE created_at < now()-interval '365 days'")
                    await pool.execute("DELETE FROM user_feedback WHERE created_at < now()-interval '365 days'")
                    await pool.execute("DELETE FROM referrals WHERE created_at < now()-interval '365 days'")
                    await pool.execute("DELETE FROM audit_events WHERE created_at < now()-interval '365 days'")
                    await pool.execute("DELETE FROM broadcast_deliveries WHERE updated_at < now()-interval '180 days'")
                    await pool.execute("DELETE FROM poll_deliveries WHERE updated_at < now()-interval '180 days'")
                    await pool.execute("DELETE FROM broadcast_jobs WHERE status IN ('sent','failed') AND created_at < now()-interval '180 days'")
                    await pool.execute("DELETE FROM poll_jobs WHERE status IN ('sent','failed') AND created_at < now()-interval '180 days'")
                    await pool.execute("DELETE FROM scheduled_announcements WHERE status IN ('sent','failed','cancelled') AND created_at < now()-interval '180 days'")
                    last_retention_cleanup = now
                if now - last_schedule_dispatch >= 15:
                    due = await dispatch_due_announcements(pool)
                    await sync_scheduled_announcements(pool)
                    if due:
                        log.info("scheduled_announcements_dispatched count=%s", due)
                    last_schedule_dispatch = now
                await pool.execute(
                    """INSERT INTO worker_heartbeats(worker_name,last_seen_at,details)
                       VALUES('broadcast',now(),'{}'::jsonb)
                       ON CONFLICT(worker_name) DO UPDATE SET last_seen_at=now(),details=EXCLUDED.details"""
                )
                if now - last_reminder_dispatch >= 900:
                    reminders = await send_unanswered_reminders(pool, bot)
                    if reminders:
                        log.info("unanswered_ticket_reminders_sent count=%s", reminders)
                    last_reminder_dispatch = now
                poll_job = await claim_poll_one(pool)
                if poll_job:
                    log.info("poll_job_claimed poll_job_id=%s", poll_job)
                await deliver_poll_batch(pool, bot)
                job = await claim_one(pool)
                if job:
                    log.info("broadcast_job_claimed job_id=%s", job["id"])
                worked = await deliver_batch(pool, bot)
                if not job and not worked:
                    await asyncio.sleep(2)
            except Exception as exc:
                log.error("broadcast_worker_cycle_failed error_type=%s", type(exc).__name__)
                await asyncio.sleep(5)
    finally:
        await bot.session.close()
        await pool.close()


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except ValidationError:
        log.error("Required worker configuration is missing or invalid.")
