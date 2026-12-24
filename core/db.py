import asyncpg
from core.config import Settings


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        self.pool = await asyncpg.create_pool(
            self.settings.database_url.get_secret_value(),
            # Keep several connections warm and allow moderate concurrent DB work.
            # The pool remains bounded to avoid exhausting the managed DB quota.
            min_size=5,
            max_size=15,
            max_inactive_connection_lifetime=300,
            command_timeout=15,
            ssl="require",
        )

    async def close(self) -> None:
        if self.pool:
            await self.pool.close()

    def require_pool(self) -> asyncpg.Pool:
        if self.pool is None:
            raise RuntimeError("Database pool is not initialized")
        return self.pool


    async def cleanup_expired_data(self) -> None:
        """Remove expired routing metadata and old rate-limit counters; never store message bodies."""
        pool = self.require_pool()
        await pool.execute(
            "DELETE FROM message_events WHERE created_at < now() - interval '7 days'"
        )

    async def message_storage_notice_seen(self, user_id: int) -> bool:
        row = await self.require_pool().fetchrow(
            "SELECT 1 FROM audit_events WHERE actor_user_id=$1 AND event_type='message_storage_notice_seen' LIMIT 1",
            user_id,
        )
        return row is not None

    async def save_inbox_message(
        self, encrypted_sender_id: str, telegram_message_id: int,
        admin_copy_message_id: int, content_type: str, body: str,
    ) -> int:
        row = await self.require_pool().fetchrow(
            """INSERT INTO inbox_messages(
                   encrypted_sender_id, telegram_message_id, admin_copy_message_id,
                   content_type, body
               ) VALUES($1,$2,$3,$4,$5) RETURNING id""",
            encrypted_sender_id, telegram_message_id, admin_copy_message_id,
            content_type[:40], body,
        )
        return int(row["id"])

    async def list_inbox_messages(self, limit: int = 10) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT id, encrypted_sender_id, telegram_message_id,
                      admin_copy_message_id, content_type, body, received_at
               FROM inbox_messages ORDER BY received_at DESC, id DESC LIMIT $1""",
            max(1, min(limit, 30)),
        )
        return [
            {"id": int(r["id"]), "encrypted_sender_id": r["encrypted_sender_id"],
             "telegram_message_id": int(r["telegram_message_id"]),
             "admin_copy_message_id": int(r["admin_copy_message_id"]),
             "content_type": r["content_type"], "body": r["body"],
             "received_at": r["received_at"]}
            for r in rows
        ]

    async def ensure_user(self, user_id: int) -> None:
        await self.require_pool().execute(
            """INSERT INTO app_users(user_id) VALUES($1)
               ON CONFLICT(user_id) DO UPDATE SET last_seen_at=now()""", user_id,
        )

    async def identity_notice_seen(self, user_id: int) -> bool:
        row = await self.require_pool().fetchrow(
            "SELECT 1 FROM audit_events WHERE actor_user_id=$1 AND event_type='identity_notice_seen' LIMIT 1",
            user_id,
        )
        return row is not None

    async def consent(self, user_id: int, kind: str) -> bool:
        row = await self.require_pool().fetchrow(
            "SELECT enabled FROM consent_records WHERE user_id=$1 AND consent_type=$2",
            user_id, kind,
        )
        return bool(row and row["enabled"])

    async def set_consent(self, user_id: int, kind: str, enabled: bool) -> None:
        await self.require_pool().execute(
            """INSERT INTO consent_records(user_id, consent_type, enabled, updated_at)
               VALUES($1,$2,$3,now())
               ON CONFLICT(user_id, consent_type)
               DO UPDATE SET enabled=EXCLUDED.enabled, updated_at=now()""",
            user_id, kind, enabled,
        )

    async def is_blocked(self, user_id: int) -> bool:
        row = await self.require_pool().fetchrow(
            "SELECT 1 FROM user_blocks WHERE user_id=$1", user_id
        )
        return row is not None

    async def check_rate(self, sender_fingerprint: str, limit: int) -> bool:
        # The rate check only needs to know whether the threshold was reached.
        # Stop the indexed scan at `limit` instead of counting every matching row.
        row = await self.require_pool().fetchrow(
            """SELECT count(*) AS n
               FROM (
                   SELECT 1
                   FROM message_events
                   WHERE sender_fingerprint=$1
                     AND created_at > now() - interval '1 hour'
                   LIMIT $2
               ) AS recent_events""",
            sender_fingerprint, limit,
        )
        return int(row["n"]) < limit

    async def add_message_event(self, sender_fingerprint: str, recipient_fingerprint: str, route_id: int) -> None:
        await self.require_pool().execute(
            """INSERT INTO message_events(sender_fingerprint, recipient_fingerprint, route_message_id)
               VALUES($1,$2,$3)""", sender_fingerprint, recipient_fingerprint, route_id,
        )

    async def save_route(self, chat_id: int, message_id: int, encrypted_sender: str) -> None:
        await self.require_pool().execute(
            """INSERT INTO reply_routes_v3(chat_id, message_id, encrypted_sender_id, expires_at)
               VALUES($1,$2,$3,NULL)
               ON CONFLICT(chat_id, message_id) DO UPDATE
               SET encrypted_sender_id=EXCLUDED.encrypted_sender_id, expires_at=NULL""",
            chat_id, message_id, encrypted_sender,
        )

    async def get_route(self, chat_id: int, message_id: int) -> str | None:
        row = await self.require_pool().fetchrow(
            """SELECT encrypted_sender_id FROM reply_routes_v3
               WHERE chat_id=$1 AND message_id=$2""", chat_id, message_id,
        )
        return row["encrypted_sender_id"] if row else None

    async def register_channel(self, channel_id: int, enabled: bool = True) -> None:
        await self.require_pool().execute(
            """INSERT INTO broadcast_channels(channel_id, enabled) VALUES($1,$2)
               ON CONFLICT(channel_id) DO UPDATE SET enabled=EXCLUDED.enabled""",
            channel_id, enabled,
        )

    async def remove_channel(self, channel_id: int) -> None:
        await self.require_pool().execute(
            "UPDATE broadcast_channels SET enabled=FALSE WHERE channel_id=$1", channel_id,
        )

    async def enqueue_channel_post(self, channel_id: int, message_id: int) -> bool:
        row = await self.require_pool().fetchrow(
            """INSERT INTO broadcast_jobs(channel_id, source_message_id)
               SELECT $1,$2 WHERE EXISTS(
                 SELECT 1 FROM broadcast_channels WHERE channel_id=$1 AND enabled=TRUE
               )
               ON CONFLICT(channel_id, source_message_id) DO NOTHING
               RETURNING id""",
            channel_id, message_id,
        )
        return row is not None

    async def enqueue_admin_broadcast(self, source_chat_id: int, message_id: int) -> bool:
        # broadcast_jobs.channel_id doubles as the Telegram source chat id for
        # admin-created jobs; channel posts use their channel id in the same field.
        row = await self.require_pool().fetchrow(
            """INSERT INTO broadcast_jobs(channel_id, source_message_id)
               VALUES($1,$2)
               ON CONFLICT(channel_id, source_message_id) DO NOTHING
               RETURNING id""",
            source_chat_id, message_id,
        )
        return row is not None

    async def report_encrypted_sender(self, report_id: int) -> str | None:
        row = await self.require_pool().fetchrow(
            """SELECT encrypted_reported_user_id FROM moderation_reports
               WHERE id=$1 AND status='open'""",
            report_id,
        )
        return row["encrypted_reported_user_id"] if row else None

    async def block_user(self, user_id: int, reason: str = "recipient_block") -> None:
        await self.require_pool().execute(
            """INSERT INTO user_blocks(user_id, reason_code) VALUES($1,$2)
               ON CONFLICT(user_id) DO UPDATE SET reason_code=EXCLUDED.reason_code""",
            user_id, reason[:40],
        )

    async def add_report(self, reporter_id: int, encrypted_reported_user: str, route_message_id: int) -> int:
        row = await self.require_pool().fetchrow(
            """INSERT INTO moderation_reports(reporter_user_id, encrypted_reported_user_id, route_message_id)
               VALUES($1,$2,$3) RETURNING id""",
            reporter_id, encrypted_reported_user, route_message_id,
        )
        return int(row["id"])

    async def add_audit(self, actor_id: int, event: str) -> None:
        await self.require_pool().execute(
            "INSERT INTO audit_events(actor_user_id, event_type) VALUES($1,$2)",
            actor_id, event[:80],
        )

    async def set_inbox_flag(self, chat_id: int, message_id: int, flag: str, enabled: bool) -> None:
        if flag not in {"favorite", "archived"}:
            raise ValueError("Unsupported inbox flag")
        if enabled:
            await self.require_pool().execute(
                """INSERT INTO inbox_message_flags(chat_id, message_id, flag)
                   VALUES($1,$2,$3) ON CONFLICT(chat_id, message_id, flag) DO NOTHING""",
                chat_id, message_id, flag,
            )
        else:
            await self.require_pool().execute(
                "DELETE FROM inbox_message_flags WHERE chat_id=$1 AND message_id=$2 AND flag=$3",
                chat_id, message_id, flag,
            )

    async def list_inbox_flags(self, chat_id: int, flag: str, limit: int = 30) -> list[int]:
        if flag not in {"favorite", "archived"}:
            raise ValueError("Unsupported inbox flag")
        rows = await self.require_pool().fetch(
            """SELECT message_id FROM inbox_message_flags
               WHERE chat_id=$1 AND flag=$2 ORDER BY created_at DESC LIMIT $3""",
            chat_id, flag, limit,
        )
        return [int(row["message_id"]) for row in rows]



    async def has_ai_consent(self, user_id: int) -> bool:
        row = await self.require_pool().fetchrow(
            "SELECT enabled FROM ai_user_consents WHERE user_id=$1", user_id
        )
        return bool(row and row["enabled"])

    async def set_ai_consent(self, user_id: int, enabled: bool) -> None:
        await self.require_pool().execute(
            """INSERT INTO ai_user_consents(user_id, enabled, updated_at)
               VALUES($1,$2,now())
               ON CONFLICT(user_id) DO UPDATE
               SET enabled=EXCLUDED.enabled, updated_at=now()""",
            user_id, enabled,
        )

    async def ai_is_enabled(self) -> bool:
        row = await self.require_pool().fetchrow(
            "SELECT enabled FROM ai_runtime_settings WHERE id=1"
        )
        return bool(row and row["enabled"])

    async def set_ai_enabled(self, enabled: bool) -> None:
        await self.require_pool().execute(
            """INSERT INTO ai_runtime_settings(id, enabled, updated_at)
               VALUES(1,$1,now())
               ON CONFLICT(id) DO UPDATE SET enabled=EXCLUDED.enabled, updated_at=now()""",
            enabled,
        )

    async def ai_is_paused_for(self, user_id: int) -> bool:
        row = await self.require_pool().fetchrow(
            "SELECT 1 FROM ai_paused_users WHERE user_id=$1", user_id
        )
        return row is not None

    async def pause_ai_for_user(self, user_id: int) -> None:
        await self.require_pool().execute(
            """INSERT INTO ai_paused_users(user_id) VALUES($1)
               ON CONFLICT(user_id) DO UPDATE SET paused_at=now()""",
            user_id,
        )

    async def resume_ai_for_user(self, user_id: int) -> None:
        await self.require_pool().execute(
            "DELETE FROM ai_paused_users WHERE user_id=$1", user_id
        )

    async def dashboard_overview(self) -> dict:
        pool = self.require_pool()
        row = await pool.fetchrow(
            """SELECT
                (SELECT count(*) FROM app_users) AS users_total,
                (SELECT count(*) FROM consent_records WHERE consent_type='anonymous' AND enabled=TRUE) AS anonymous_opt_in,
                (SELECT count(*) FROM consent_records WHERE consent_type='broadcast' AND enabled=TRUE) AS broadcast_opt_in,
                (SELECT count(*) FROM user_blocks) AS blocked_users,
                (SELECT count(*) FROM moderation_reports WHERE status='open') AS open_reports,
                (SELECT count(*) FROM broadcast_jobs WHERE status='queued') AS queued_broadcasts,
                (SELECT count(*) FROM broadcast_jobs WHERE status='processing') AS processing_broadcasts,
                (SELECT count(*) FROM broadcast_jobs WHERE status='failed') AS failed_broadcasts"""
        )
        return {key: int(row[key]) for key in row.keys()}

    async def dashboard_reports(self, limit: int = 50) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT id, reporter_user_id, route_message_id, status, created_at
               FROM moderation_reports ORDER BY created_at DESC LIMIT $1""", limit
        )
        return [
            {"id": int(r["id"]), "reporter_user_id": int(r["reporter_user_id"]),
             "route_message_id": int(r["route_message_id"]), "status": r["status"],
             "created_at": r["created_at"].isoformat()}
            for r in rows
        ]

    async def dashboard_audit(self, limit: int = 50) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT id, actor_user_id, event_type, created_at
               FROM audit_events ORDER BY created_at DESC LIMIT $1""", limit
        )
        return [
            {"id": int(r["id"]), "actor_user_id": int(r["actor_user_id"]) if r["actor_user_id"] is not None else None,
             "event_type": r["event_type"], "created_at": r["created_at"].isoformat()}
            for r in rows
        ]

    async def unblock_user(self, user_id: int) -> bool:
        result = await self.require_pool().execute(
            "DELETE FROM user_blocks WHERE user_id=$1", user_id,
        )
        return result.endswith(" 1")

    async def dashboard_channels(self) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT channel_id, enabled, created_at
               FROM broadcast_channels ORDER BY created_at DESC LIMIT 100"""
        )
        return [
            {"channel_id": int(r["channel_id"]), "enabled": bool(r["enabled"]),
             "created_at": r["created_at"].isoformat()}
            for r in rows
        ]

    async def dashboard_users(self, limit: int = 50) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT u.user_id, u.created_at, u.last_seen_at,
                      (b.user_id IS NOT NULL) AS blocked,
                      COALESCE(bool_or(c.consent_type='anonymous' AND c.enabled), FALSE) AS anonymous_enabled,
                      COALESCE(bool_or(c.consent_type='broadcast' AND c.enabled), FALSE) AS broadcast_enabled
               FROM app_users u
               LEFT JOIN user_blocks b ON b.user_id=u.user_id
               LEFT JOIN consent_records c ON c.user_id=u.user_id
               GROUP BY u.user_id, u.created_at, u.last_seen_at, b.user_id
               ORDER BY u.last_seen_at DESC LIMIT $1""",
            limit,
        )
        return [
            {"user_id": int(r["user_id"]), "created_at": r["created_at"].isoformat(),
             "last_seen_at": r["last_seen_at"].isoformat(), "blocked": bool(r["blocked"]),
             "anonymous_enabled": bool(r["anonymous_enabled"]),
             "broadcast_enabled": bool(r["broadcast_enabled"])}
            for r in rows
        ]

    async def update_report_status(self, report_id: int, status: str) -> bool:
        result = await self.require_pool().execute(
            "UPDATE moderation_reports SET status=$2 WHERE id=$1 AND status='open'",
            report_id, status,
        )
        return result.endswith(" 1")
