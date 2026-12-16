import asyncpg
from urllib.parse import urlsplit
from core.config import Settings


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        database_url = self.settings.database_url.get_secret_value()
        host = urlsplit(database_url).hostname
        ssl = None if host in {"localhost", "127.0.0.1"} else "require"
        self.pool = await asyncpg.create_pool(
            database_url,
            min_size=1, max_size=5, command_timeout=15, ssl=ssl,
        )

    async def close(self) -> None:
        if self.pool:
            await self.pool.close()

    def require_pool(self) -> asyncpg.Pool:
        if self.pool is None:
            raise RuntimeError("Database pool is not initialized")
        return self.pool

    async def ensure_user(self, user_id: int) -> None:
        await self.require_pool().execute(
            """INSERT INTO app_users(user_id) VALUES($1)
               ON CONFLICT(user_id) DO UPDATE SET last_seen_at=now()""", user_id,
        )

    async def current_identity_notice_version(self) -> int:
        import json
        value = await self.require_pool().fetchval(
            "SELECT setting_value FROM bot_settings WHERE setting_key='identity_notice_version'"
        )
        if value is None:
            return 2
        if isinstance(value, str):
            value = json.loads(value)
        return max(1, int(value))

    async def identity_notice_seen(self, user_id: int) -> bool:
        version = await self.current_identity_notice_version()
        event_type = f"identity_notice_v{version}_seen"
        row = await self.require_pool().fetchrow(
            "SELECT 1 FROM audit_events WHERE actor_user_id=$1 AND event_type=$2 LIMIT 1",
            user_id, event_type,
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
        effective_limit = await self.get_rate_limit(limit)
        async with self.require_pool().acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended($1,0))",
                    sender_fingerprint,
                )
                count = await conn.fetchval(
                    """SELECT count(*) FROM rate_limit_events
                       WHERE sender_fingerprint=$1 AND created_at > now()-interval '1 hour'""",
                    sender_fingerprint,
                )
                if int(count or 0) >= effective_limit:
                    return False
                await conn.execute(
                    "INSERT INTO rate_limit_events(sender_fingerprint) VALUES($1)",
                    sender_fingerprint,
                )
                return True

    async def add_message_event(self, sender_fingerprint: str, recipient_fingerprint: str, route_id: int) -> None:
        await self.require_pool().execute(
            """INSERT INTO message_events(sender_fingerprint, recipient_fingerprint, route_message_id)
               VALUES($1,$2,$3)""", sender_fingerprint, recipient_fingerprint, route_id,
        )

    async def save_route(
        self, chat_id: int, message_id: int, encrypted_sender: str,
        ttl_days: int, sender_fingerprint: str | None = None,
    ) -> None:
        await self.require_pool().execute(
            """INSERT INTO reply_routes_v3
               (chat_id,message_id,encrypted_sender_id,expires_at,sender_fingerprint)
               VALUES($1,$2,$3,now()+($4 * interval '1 day'),$5)
               ON CONFLICT(chat_id,message_id) DO UPDATE
               SET encrypted_sender_id=EXCLUDED.encrypted_sender_id,
                   expires_at=EXCLUDED.expires_at,
                   sender_fingerprint=EXCLUDED.sender_fingerprint""",
            chat_id, message_id, encrypted_sender, ttl_days, sender_fingerprint,
        )

    async def get_route(self, chat_id: int, message_id: int) -> str | None:
        row = await self.require_pool().fetchrow(
            """SELECT encrypted_sender_id FROM reply_routes_v3
               WHERE chat_id=$1 AND message_id=$2 AND expires_at > now()""", chat_id, message_id,
        )
        return row["encrypted_sender_id"] if row else None

    async def set_pending_recipient(self, sender_id: int, recipient_id: int) -> None:
        await self.require_pool().execute(
            """INSERT INTO pending_recipients(sender_user_id, recipient_user_id, expires_at)
               VALUES($1,$2,now()+interval '10 minutes')
               ON CONFLICT(sender_user_id) DO UPDATE
               SET recipient_user_id=EXCLUDED.recipient_user_id, expires_at=EXCLUDED.expires_at""",
            sender_id, recipient_id,
        )

    async def get_pending_recipient(self, sender_id: int) -> int | None:
        await self.require_pool().execute(
            "DELETE FROM pending_recipients WHERE sender_user_id=$1 AND expires_at <= now()",
            sender_id,
        )
        row = await self.require_pool().fetchrow(
            "SELECT recipient_user_id FROM pending_recipients WHERE sender_user_id=$1",
            sender_id,
        )
        return int(row["recipient_user_id"]) if row else None

    async def clear_pending_recipient(self, sender_id: int) -> None:
        await self.require_pool().execute(
            "DELETE FROM pending_recipients WHERE sender_user_id=$1", sender_id,
        )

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

    async def add_report(
        self, reporter_id: int, encrypted_reported_user: str, route_message_id: int,
        reported_user_fingerprint: str | None = None,
    ) -> int:
        row = await self.require_pool().fetchrow(
            """INSERT INTO moderation_reports
               (reporter_user_id,encrypted_reported_user_id,route_message_id,reported_user_fingerprint)
               VALUES($1,$2,$3,$4) RETURNING id""",
            reporter_id, encrypted_reported_user, route_message_id, reported_user_fingerprint,
        )
        return int(row["id"])

    async def add_audit(self, actor_id: int, event: str) -> None:
        await self.require_pool().execute(
            "INSERT INTO audit_events(actor_user_id, event_type) VALUES($1,$2)",
            actor_id, event[:80],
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

    async def get_user_preferences(self, user_id: int) -> dict:
        row = await self.require_pool().fetchrow(
            """SELECT language, announcement_opt_out, reply_notifications
               FROM user_preferences WHERE user_id=$1""",
            user_id,
        )
        if row is None:
            return {"language": "fa", "announcement_opt_out": False, "reply_notifications": True}
        return {
            "language": row["language"],
            "announcement_opt_out": bool(row["announcement_opt_out"]),
            "reply_notifications": bool(row["reply_notifications"]),
        }

    async def set_reply_notifications(self, user_id: int, enabled: bool) -> None:
        await self.require_pool().execute(
            """INSERT INTO user_preferences(user_id,reply_notifications,updated_at)
               VALUES($1,$2,now())
               ON CONFLICT(user_id) DO UPDATE
               SET reply_notifications=EXCLUDED.reply_notifications,updated_at=now()""",
            user_id, enabled,
        )

    async def add_notification(
        self, user_id: int, notification_type: str, payload: dict, idempotency_key: str,
    ) -> None:
        import json
        await self.require_pool().execute(
            """INSERT INTO notification_outbox
               (user_id,notification_type,payload,idempotency_key,status)
               VALUES($1,$2,$3::jsonb,$4,'sent')
               ON CONFLICT(idempotency_key) DO NOTHING""",
            user_id, notification_type[:40], json.dumps(payload), idempotency_key[:120],
        )

    async def user_notifications(self, user_id: int, limit: int = 20) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT id,notification_type,payload,status,created_at,read_at
               FROM notification_outbox WHERE user_id=$1
               ORDER BY created_at DESC LIMIT $2""",
            user_id, limit,
        )
        return [{"id": int(r["id"]), "type": r["notification_type"], "payload": r["payload"],
                 "status": r["status"], "created_at": r["created_at"].isoformat(),
                 "read": r["read_at"] is not None} for r in rows]

    async def mark_notifications_read(self, user_id: int) -> int:
        result = await self.require_pool().execute(
            "UPDATE notification_outbox SET read_at=now() WHERE user_id=$1 AND read_at IS NULL",
            user_id,
        )
        return int(result.split()[-1])

    async def record_referral(self, referrer_id: int, referred_id: int, source_code: str) -> bool:
        if referrer_id == referred_id or referrer_id <= 0 or referred_id <= 0:
            return False
        row = await self.require_pool().fetchrow(
            """INSERT INTO referrals(referrer_user_id,referred_user_id,source_code)
               SELECT $1,$2,$3 WHERE EXISTS(SELECT 1 FROM app_users WHERE user_id=$1)
               ON CONFLICT(referred_user_id) DO NOTHING
               RETURNING id""",
            referrer_id, referred_id, source_code[:32],
        )
        return row is not None

    async def referral_count(self, user_id: int) -> int:
        value = await self.require_pool().fetchval(
            "SELECT count(*) FROM referrals WHERE referrer_user_id=$1",
            user_id,
        )
        return int(value or 0)

    async def add_admin_notification(self, admin_id: int, notification_type: str, summary: str) -> None:
        await self.require_pool().execute(
            """INSERT INTO admin_notifications(admin_user_id,notification_type,summary)
               SELECT telegram_user_id,$2,$3 FROM admin_accounts
               WHERE telegram_user_id=$1 AND active=TRUE""",
            admin_id, notification_type[:40], summary[:240],
        )

    async def list_admin_notifications(self, admin_id: int, limit: int = 20) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT id,notification_type,summary,created_at,read_at
               FROM admin_notifications WHERE admin_user_id=$1
               ORDER BY created_at DESC LIMIT $2""",
            admin_id, limit,
        )
        return [{"id": int(r["id"]), "type": r["notification_type"], "summary": r["summary"],
                 "created_at": r["created_at"].isoformat(), "read": r["read_at"] is not None} for r in rows]

    async def mark_admin_notifications_read(self, admin_id: int) -> int:
        result = await self.require_pool().execute(
            "UPDATE admin_notifications SET read_at=now() WHERE admin_user_id=$1 AND read_at IS NULL",
            admin_id,
        )
        return int(result.split()[-1])

    async def set_user_language(self, user_id: int, language: str) -> None:
        if language not in {"fa", "en"}:
            raise ValueError("Unsupported language")
        await self.require_pool().execute(
            """INSERT INTO user_preferences(user_id,language,updated_at)
               VALUES($1,$2,now())
               ON CONFLICT(user_id) DO UPDATE
               SET language=EXCLUDED.language,updated_at=now()""",
            user_id, language,
        )

    async def set_announcement_opt_out(self, user_id: int, opted_out: bool) -> None:
        await self.require_pool().execute(
            """INSERT INTO user_preferences(user_id, announcement_opt_out, updated_at)
               VALUES($1,$2,now())
               ON CONFLICT(user_id) DO UPDATE
               SET announcement_opt_out=EXCLUDED.announcement_opt_out, updated_at=now()""",
            user_id, opted_out,
        )

    async def record_inbound_conversation_message(
        self, sender_id: int, recipient_id: int, route_message_id: int, message_type: str
    ) -> str:
        """Record message metadata only; never persist Telegram text or media."""
        import secrets

        pool = self.require_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended($1::text || ':' || $2::text, 0))",
                    str(sender_id), str(recipient_id),
                )
                row = await conn.fetchrow(
                    """SELECT id, public_ref FROM conversations
                       WHERE sender_user_id=$1 AND recipient_user_id=$2
                         AND status IN ('open','pending')
                       ORDER BY updated_at DESC LIMIT 1 FOR UPDATE""",
                    sender_id, recipient_id,
                )
                if row is None:
                    public_ref = f"RZ-{secrets.token_hex(4).upper()}"
                    row = await conn.fetchrow(
                        """INSERT INTO conversations
                           (public_ref, sender_user_id, recipient_user_id, message_count, last_route_message_id)
                           VALUES($1,$2,$3,1,$4)
                           RETURNING id, public_ref""",
                        public_ref, sender_id, recipient_id, route_message_id,
                    )
                else:
                    await conn.execute(
                        """UPDATE conversations SET message_count=message_count+1,status='open',
                           last_route_message_id=$2,last_message_at=now(),updated_at=now()
                           WHERE id=$1""",
                        row["id"], route_message_id,
                    )
                await conn.execute(
                    """INSERT INTO conversation_events
                       (conversation_id,event_type,message_type,route_message_id,actor_user_id)
                       VALUES($1,'message_received',$2,$3,$4)""",
                    row["id"], message_type[:24], route_message_id, sender_id,
                )
                return str(row["public_ref"])

    async def mark_conversation_replied(self, sender_id: int, recipient_id: int, admin_id: int) -> None:
        async with self.require_pool().acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """UPDATE conversations SET status='pending',last_message_at=now(),updated_at=now()
                       WHERE sender_user_id=$1 AND recipient_user_id=$2
                         AND status IN ('open','pending')
                       RETURNING id""",
                    sender_id, recipient_id,
                )
                if row is not None:
                    await conn.execute(
                        """INSERT INTO conversation_events
                           (conversation_id,event_type,actor_user_id)
                           VALUES($1,'admin_replied',$2)""",
                        row["id"], admin_id,
                    )

    async def user_latest_conversation(self, user_id: int) -> dict | None:
        row = await self.require_pool().fetchrow(
            """SELECT public_ref,status,category,priority,message_count,created_at,updated_at
               FROM conversations WHERE sender_user_id=$1
               ORDER BY updated_at DESC LIMIT 1""",
            user_id,
        )
        if row is None:
            return None
        return {
            "public_ref": row["public_ref"], "status": row["status"],
            "category": row["category"], "priority": row["priority"],
            "message_count": int(row["message_count"]),
            "created_at": row["created_at"].isoformat(),
            "updated_at": row["updated_at"].isoformat(),
        }

    async def update_conversation(
        self, public_ref: str, status: str | None = None,
        priority: str | None = None, category: str | None = None,
    ) -> bool:
        row = await self.require_pool().fetchrow(
            """UPDATE conversations
               SET status=COALESCE($2,status),
                   priority=COALESCE($3,priority),
                   category=COALESCE($4,category),
                   updated_at=now(),
                   resolved_at=CASE
                     WHEN COALESCE($2,status) IN ('resolved','closed') THEN COALESCE(resolved_at,now())
                     ELSE NULL
                   END
               WHERE public_ref=$1
               RETURNING id""",
            public_ref, status, priority, category,
        )
        return row is not None

    async def dashboard_conversations(
        self, limit: int = 50, status: str | None = None, query: str | None = None,
        priority: str | None = None, category: str | None = None,
    ) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT public_ref,sender_user_id,status,category,priority,assigned_admin_id,message_count,
                      created_at,updated_at,last_message_at
               FROM conversations
               WHERE ($2::text IS NULL OR status=$2)
                 AND ($3::text IS NULL OR public_ref ILIKE '%' || $3 || '%'
                      OR sender_user_id::text LIKE '%' || $3 || '%')
                 AND ($4::text IS NULL OR priority=$4)
                 AND ($5::text IS NULL OR category ILIKE '%' || $5 || '%')
               ORDER BY updated_at DESC LIMIT $1""",
            limit, status, query, priority, category,
        )
        return [
            {"public_ref": r["public_ref"], "sender_user_id": int(r["sender_user_id"]),
             "status": r["status"], "category": r["category"], "priority": r["priority"],
             "assigned_admin_id": int(r["assigned_admin_id"]) if r["assigned_admin_id"] is not None else None,
             "message_count": int(r["message_count"]), "created_at": r["created_at"].isoformat(),
             "updated_at": r["updated_at"].isoformat(), "last_message_at": r["last_message_at"].isoformat()}
            for r in rows
        ]

    async def add_automation_rule(
        self, creator_id: int, action_type: str, action_value: str,
        message_type: str | None = None,
    ) -> int:
        if action_type not in {"set_priority", "set_category", "notify_admins"}:
            raise ValueError("Unsupported automation action")
        if message_type is not None and message_type not in {
            "text", "photo", "video", "voice", "audio", "document", "animation", "video_note"
        }:
            raise ValueError("Unsupported Telegram message type")
        value = action_value.strip()
        if action_type == "set_priority" and value not in {"low", "normal", "high", "urgent"}:
            raise ValueError("Invalid priority")
        if action_type == "set_category" and not 1 <= len(value) <= 40:
            raise ValueError("Invalid category")
        if action_type == "notify_admins" and value != "notify":
            raise ValueError("notify_admins action value must be notify")
        row = await self.require_pool().fetchrow(
            """INSERT INTO automation_rules(trigger_type,message_type,action_type,action_value,created_by)
               VALUES('new_ticket',$1,$2,$3,$4) RETURNING id""",
            message_type, action_type, value, creator_id,
        )
        return int(row["id"])

    async def list_automation_rules(self) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT id,trigger_type,message_type,action_type,action_value,enabled,created_by,created_at
               FROM automation_rules ORDER BY id DESC LIMIT 100"""
        )
        return [{"id": int(r["id"]), "trigger_type": r["trigger_type"],
                 "message_type": r["message_type"], "action_type": r["action_type"],
                 "action_value": r["action_value"], "enabled": bool(r["enabled"]),
                 "created_by": int(r["created_by"]), "created_at": r["created_at"].isoformat()}
                for r in rows]

    async def delete_automation_rule(self, rule_id: int) -> bool:
        result = await self.require_pool().execute(
            "DELETE FROM automation_rules WHERE id=$1",
            rule_id,
        )
        return result.endswith(" 1")

    async def apply_ticket_automation(self, public_ref: str, message_type: str) -> int:
        rules = await self.require_pool().fetch(
            """SELECT id,action_type,action_value FROM automation_rules
               WHERE enabled=TRUE AND trigger_type='new_ticket'
                 AND (message_type IS NULL OR message_type=$1)
               ORDER BY id""",
            message_type[:24],
        )
        applied = 0
        async with self.require_pool().acquire() as conn:
            async with conn.transaction():
                conversation_id = await conn.fetchval(
                    "SELECT id FROM conversations WHERE public_ref=$1 FOR UPDATE",
                    public_ref,
                )
                if conversation_id is None:
                    return 0
                claimed = await conn.fetchrow(
                    """UPDATE conversations SET automation_triggered_at=now()
                       WHERE id=$1 AND automation_triggered_at IS NULL
                       RETURNING id""",
                    conversation_id,
                )
                if claimed is None:
                    return 0
                for rule in rules:
                    if rule["action_type"] == "set_priority":
                        await conn.execute(
                            "UPDATE conversations SET priority=$2,updated_at=now() WHERE id=$1",
                            conversation_id, rule["action_value"],
                        )
                    elif rule["action_type"] == "set_category":
                        await conn.execute(
                            "UPDATE conversations SET category=$2,updated_at=now() WHERE id=$1",
                            conversation_id, rule["action_value"],
                        )
                    elif rule["action_type"] == "notify_admins":
                        await conn.execute(
                            """INSERT INTO admin_notifications(admin_user_id,notification_type,summary)
                               SELECT telegram_user_id,'automation_rule',
                                      'قانون اتوماسیون روی درخواست ' || $1 || ' اجرا شد.'
                               FROM admin_accounts WHERE active=TRUE""",
                            public_ref,
                        )
                    await conn.execute(
                        """INSERT INTO conversation_events(conversation_id,event_type)
                           VALUES($1,'automation_applied')""",
                        conversation_id,
                    )
                    applied += 1
        return applied

    async def assign_conversation(self, public_ref: str, admin_id: int, actor_id: int) -> bool:
        if await self.admin_role(admin_id) not in {"owner", "supervisor", "support_agent"}:
            return False
        async with self.require_pool().acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """UPDATE conversations SET assigned_admin_id=$2,updated_at=now()
                       WHERE public_ref=$1 RETURNING id""",
                    public_ref, admin_id,
                )
                if row is None:
                    return False
                await conn.execute(
                    """INSERT INTO conversation_events(conversation_id,event_type,actor_user_id)
                       VALUES($1,'assigned',$2)""",
                    row["id"], actor_id,
                )
                return True

    async def ensure_owner_admin(self, telegram_user_id: int, email: str | None = None) -> None:
        async with self.require_pool().acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """INSERT INTO admin_accounts(telegram_user_id,email,role)
                       VALUES($1,$2,'owner')
                       ON CONFLICT(telegram_user_id) DO UPDATE SET
                         email=COALESCE(EXCLUDED.email,admin_accounts.email),
                         role='owner',active=TRUE,updated_at=now()
                       RETURNING (xmax=0) AS inserted""",
                    telegram_user_id, email.lower().strip() if email else None,
                )
                if row and row["inserted"]:
                    await conn.execute(
                        """INSERT INTO bot_settings(setting_key,setting_value)
                           VALUES('identity_notice_version','3'::jsonb)
                           ON CONFLICT(setting_key) DO UPDATE
                           SET setting_value=to_jsonb((bot_settings.setting_value::text)::int+1),
                               updated_at=now()"""
                    )

    async def dashboard_admin_by_email(self, email: str) -> dict | None:
        row = await self.require_pool().fetchrow(
            """SELECT telegram_user_id,email,role,active FROM admin_accounts
               WHERE lower(email)=lower($1) AND active=TRUE""",
            email.strip(),
        )
        if row is None:
            return None
        return {"telegram_user_id": int(row["telegram_user_id"]),
                "email": row["email"], "role": row["role"], "active": bool(row["active"])}

    async def set_admin_email(self, telegram_user_id: int, email: str) -> bool:
        row = await self.require_pool().fetchrow(
            """UPDATE admin_accounts SET email=$2,updated_at=now()
               WHERE telegram_user_id=$1 AND active=TRUE AND role<>'owner'
               RETURNING telegram_user_id""",
            telegram_user_id, email.strip().lower(),
        )
        return row is not None

    async def active_admin_ids(self) -> list[int]:
        rows = await self.require_pool().fetch(
            "SELECT telegram_user_id FROM admin_accounts WHERE active=TRUE ORDER BY role,created_at"
        )
        return [int(row["telegram_user_id"]) for row in rows]

    async def admin_role(self, telegram_user_id: int) -> str | None:
        row = await self.require_pool().fetchrow(
            "SELECT role FROM admin_accounts WHERE telegram_user_id=$1 AND active=TRUE",
            telegram_user_id,
        )
        return row["role"] if row else None

    async def add_admin(self, telegram_user_id: int, role: str, created_by: int) -> bool:
        if role not in {"supervisor", "support_agent", "analyst"}:
            raise ValueError("Invalid admin role")
        async with self.require_pool().acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """INSERT INTO admin_accounts(telegram_user_id,role,created_by)
                       VALUES($1,$2,$3)
                       ON CONFLICT(telegram_user_id) DO UPDATE
                       SET role=EXCLUDED.role,active=TRUE,created_by=EXCLUDED.created_by,updated_at=now()
                       RETURNING telegram_user_id""",
                    telegram_user_id, role, created_by,
                )
                if row is not None:
                    await conn.execute(
                        """INSERT INTO bot_settings(setting_key,setting_value)
                           VALUES('identity_notice_version','3'::jsonb)
                           ON CONFLICT(setting_key) DO UPDATE
                           SET setting_value=to_jsonb((bot_settings.setting_value::text)::int+1),
                               updated_at=now()"""
                    )
                return row is not None

    async def remove_admin(self, telegram_user_id: int) -> bool:
        async with self.require_pool().acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """UPDATE admin_accounts SET active=FALSE,updated_at=now()
                       WHERE telegram_user_id=$1 AND role<>'owner'
                       RETURNING telegram_user_id""",
                    telegram_user_id,
                )
                if row is None:
                    return False
                await conn.execute(
                    "UPDATE conversations SET assigned_admin_id=NULL,updated_at=now() WHERE assigned_admin_id=$1",
                    telegram_user_id,
                )
                await conn.execute(
                    """INSERT INTO bot_settings(setting_key,setting_value)
                       VALUES('identity_notice_version','3'::jsonb)
                       ON CONFLICT(setting_key) DO UPDATE
                       SET setting_value=to_jsonb((bot_settings.setting_value::text)::int+1),
                           updated_at=now()"""
                )
                return True

    async def dashboard_admins(self) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT telegram_user_id, email, role, active, created_by, created_at
               FROM admin_accounts ORDER BY created_at"""
        )
        return [{"telegram_user_id": int(r["telegram_user_id"]), "email": r["email"], "role": r["role"],
                 "active": bool(r["active"]), "created_by": r["created_by"],
                 "created_at": r["created_at"].isoformat()} for r in rows]

    async def save_reply(self, owner_id: int, shortcut: str, title: str, body: str) -> None:
        await self.require_pool().execute(
            """INSERT INTO saved_replies(owner_user_id,shortcut,title,body)
               VALUES($1,$2,$3,$4)
               ON CONFLICT(owner_user_id,shortcut) DO UPDATE
               SET title=EXCLUDED.title, body=EXCLUDED.body, updated_at=now()""",
            owner_id, shortcut, title, body,
        )

    async def list_saved_replies(self, owner_id: int) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT shortcut,title,body,updated_at FROM saved_replies
               WHERE owner_user_id=$1 ORDER BY shortcut LIMIT 50""",
            owner_id,
        )
        return [{"shortcut": r["shortcut"], "title": r["title"], "body": r["body"],
                 "updated_at": r["updated_at"].isoformat()} for r in rows]

    async def delete_saved_reply(self, owner_id: int, shortcut: str) -> bool:
        result = await self.require_pool().execute(
            "DELETE FROM saved_replies WHERE owner_user_id=$1 AND shortcut=$2",
            owner_id, shortcut,
        )
        return result.endswith(" 1")

    async def get_saved_reply(self, owner_id: int, shortcut: str) -> dict | None:
        row = await self.require_pool().fetchrow(
            "SELECT shortcut,title,body FROM saved_replies WHERE owner_user_id=$1 AND shortcut=$2",
            owner_id, shortcut,
        )
        return dict(row) if row else None

    async def enqueue_scheduled_announcement(
        self, creator_id: int, source_chat_id: int, source_message_id: int, scheduled_at,
    ) -> int | None:
        row = await self.require_pool().fetchrow(
            """INSERT INTO scheduled_announcements
               (created_by,source_chat_id,source_message_id,scheduled_at)
               VALUES($1,$2,$3,$4)
               ON CONFLICT(source_chat_id,source_message_id) DO UPDATE
               SET created_by=EXCLUDED.created_by,scheduled_at=EXCLUDED.scheduled_at,
                   status='queued',broadcast_job_id=NULL,sent_at=NULL,created_at=now()
               WHERE scheduled_announcements.status='cancelled'
               RETURNING id""",
            creator_id, source_chat_id, source_message_id, scheduled_at,
        )
        return int(row["id"]) if row else None

    async def cancel_scheduled_announcement(self, announcement_id: int, actor_id: int) -> bool:
        result = await self.require_pool().execute(
            """UPDATE scheduled_announcements SET status='cancelled'
               WHERE id=$1 AND created_by=$2 AND status='queued'""",
            announcement_id, actor_id,
        )
        return result.endswith(" 1")

    async def list_scheduled_announcements(self, limit: int = 50) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT id,created_by,scheduled_at,status FROM scheduled_announcements
               ORDER BY scheduled_at DESC LIMIT $1""",
            limit,
        )
        return [{"id": int(r["id"]), "created_by": int(r["created_by"]),
                 "scheduled_at": r["scheduled_at"].isoformat(), "status": r["status"]} for r in rows]

    async def enqueue_due_announcements(self) -> int:
        async with self.require_pool().acquire() as conn:
            async with conn.transaction():
                rows = await conn.fetch(
                    """SELECT id,source_chat_id,source_message_id
                       FROM scheduled_announcements
                       WHERE status='queued' AND scheduled_at <= now()
                       ORDER BY scheduled_at FOR UPDATE SKIP LOCKED LIMIT 20"""
                )
                for row in rows:
                    job = await conn.fetchrow(
                        """INSERT INTO broadcast_jobs(channel_id,source_message_id)
                           VALUES($1,$2) ON CONFLICT(channel_id,source_message_id)
                           DO UPDATE SET source_message_id=EXCLUDED.source_message_id
                           RETURNING id""",
                        row["source_chat_id"], row["source_message_id"],
                    )
                    await conn.execute(
                        """UPDATE scheduled_announcements
                           SET status='processing', broadcast_job_id=$2 WHERE id=$1""",
                        row["id"], job["id"],
                    )
                return len(rows)

    async def sync_scheduled_announcement_status(self) -> None:
        await self.require_pool().execute(
            """UPDATE scheduled_announcements s
               SET status=CASE WHEN j.status='sent' THEN 'sent'
                               WHEN j.status='failed' THEN 'failed'
                               ELSE s.status END,
                   sent_at=CASE WHEN j.status='sent' THEN COALESCE(s.sent_at,now()) ELSE s.sent_at END
               FROM broadcast_jobs j
               WHERE s.broadcast_job_id=j.id AND s.status='processing'
                 AND j.status IN ('sent','failed')"""
        )

    async def enqueue_poll(self, creator_id: int, question: str, options: list[str]) -> int:
        import json
        row = await self.require_pool().fetchrow(
            """INSERT INTO poll_jobs(created_by,question,options)
               VALUES($1,$2,$3::jsonb) RETURNING id""",
            creator_id, question[:300], json.dumps(options),
        )
        return int(row["id"])

    async def dashboard_polls(self, limit: int = 50) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT p.id,p.question,p.status,p.created_at,
                      count(d.id) AS recipients,
                      count(d.id) FILTER (WHERE d.status='sent') AS delivered,
                      count(d.id) FILTER (WHERE d.status='failed') AS failed
               FROM poll_jobs p LEFT JOIN poll_deliveries d ON d.poll_job_id=p.id
               GROUP BY p.id ORDER BY p.created_at DESC LIMIT $1""",
            limit,
        )
        return [{"id": int(r["id"]), "question": r["question"], "status": r["status"],
                 "created_at": r["created_at"].isoformat(), "recipients": int(r["recipients"]),
                 "delivered": int(r["delivered"]), "failed": int(r["failed"])} for r in rows]

    async def add_feedback(self, user_id: int, rating: int, comment: str = "") -> int:
        row = await self.require_pool().fetchrow(
            """INSERT INTO user_feedback(user_id,rating,comment)
               VALUES($1,$2,$3) RETURNING id""",
            user_id, rating, comment[:500] or None,
        )
        return int(row["id"])

    async def dashboard_analytics(self, days: int = 30) -> dict:
        if not 1 <= days <= 365:
            raise ValueError("days must be between 1 and 365")
        rows = await self.require_pool().fetch(
            """SELECT date_trunc('day',created_at)::date AS day, count(*) AS conversations
               FROM conversations
               WHERE created_at >= now() - ($1::int * interval '1 day')
               GROUP BY 1 ORDER BY 1""",
            days,
        )
        totals = await self.require_pool().fetchrow(
            """SELECT
               (SELECT count(*) FROM conversations WHERE created_at >= now()-($1::int * interval '1 day')) AS conversations,
               (SELECT count(*) FROM user_feedback WHERE created_at >= now()-($1::int * interval '1 day')) AS feedback,
               (SELECT count(*) FROM scheduled_announcements WHERE created_at >= now()-($1::int * interval '1 day')) AS scheduled,
               (SELECT count(*) FROM conversations WHERE status IN ('open','pending')) AS active_conversations""",
            days,
        )
        return {
            "days": days,
            "totals": {key: int(totals[key]) for key in totals.keys()},
            "daily": [{"date": row["day"].isoformat(), "conversations": int(row["conversations"])} for row in rows],
        }

    async def dashboard_feedback(self, limit: int = 50) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT id,user_id,rating,category,comment,status,created_at
               FROM user_feedback ORDER BY created_at DESC LIMIT $1""",
            limit,
        )
        return [{"id": int(r["id"]), "user_id": int(r["user_id"]), "rating": int(r["rating"]),
                 "category": r["category"], "comment": r["comment"], "status": r["status"],
                 "created_at": r["created_at"].isoformat()} for r in rows]

    async def get_rate_limit(self, default: int = 20) -> int:
        import json
        value = await self.require_pool().fetchval(
            "SELECT setting_value FROM bot_settings WHERE setting_key='rate_limit_per_hour'"
        )
        if value is None:
            return default
        if isinstance(value, str):
            value = json.loads(value)
        try:
            return max(1, min(500, int(value)))
        except (TypeError, ValueError):
            return default

    async def set_rate_limit(self, limit: int, actor_id: int) -> None:
        if not 1 <= limit <= 500:
            raise ValueError("Rate limit must be between 1 and 500")
        await self.require_pool().execute(
            """INSERT INTO bot_settings(setting_key,setting_value,updated_by,updated_at)
               VALUES('rate_limit_per_hour',to_jsonb($1::int),$2,now())
               ON CONFLICT(setting_key) DO UPDATE
               SET setting_value=EXCLUDED.setting_value,updated_by=EXCLUDED.updated_by,updated_at=now()""",
            limit, actor_id,
        )

    async def maintenance_mode(self) -> bool:
        import json
        value = await self.require_pool().fetchval(
            "SELECT setting_value FROM bot_settings WHERE setting_key='maintenance_mode'"
        )
        if value is None:
            return False
        if isinstance(value, str):
            value = json.loads(value)
        return bool(value)

    async def set_maintenance_mode(self, enabled: bool, actor_id: int) -> None:
        await self.require_pool().execute(
            """INSERT INTO bot_settings(setting_key,setting_value,updated_by,updated_at)
               VALUES('maintenance_mode',to_jsonb($1::boolean),$2,now())
               ON CONFLICT(setting_key) DO UPDATE
               SET setting_value=EXCLUDED.setting_value, updated_by=EXCLUDED.updated_by, updated_at=now()""",
            enabled, actor_id,
        )

    async def worker_heartbeat(self, worker_name: str, details: dict | None = None) -> None:
        import json
        await self.require_pool().execute(
            """INSERT INTO worker_heartbeats(worker_name,last_seen_at,details)
               VALUES($1,now(),$2::jsonb)
               ON CONFLICT(worker_name) DO UPDATE
               SET last_seen_at=now(), details=EXCLUDED.details""",
            worker_name, json.dumps(details or {}),
        )

    async def legacy_reply_routes_v3(self) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT chat_id,message_id,encrypted_sender_id FROM reply_routes_v3
               WHERE sender_fingerprint IS NULL"""
        )
        return [{"chat_id": int(r["chat_id"]), "message_id": int(r["message_id"]),
                 "encrypted_sender_id": r["encrypted_sender_id"]} for r in rows]

    async def legacy_reply_routes_v2(self) -> list[dict]:
        rows = await self.require_pool().fetch(
            "SELECT message_id,encrypted_sender_id FROM reply_routes_v2"
        )
        return [{"message_id": int(r["message_id"]), "encrypted_sender_id": r["encrypted_sender_id"]}
                for r in rows]

    async def delete_legacy_route_v3(self, chat_id: int, message_id: int) -> None:
        await self.require_pool().execute(
            "DELETE FROM reply_routes_v3 WHERE chat_id=$1 AND message_id=$2",
            chat_id, message_id,
        )

    async def legacy_moderation_reports(self) -> list[dict]:
        rows = await self.require_pool().fetch(
            """SELECT id,encrypted_reported_user_id FROM moderation_reports
               WHERE reported_user_fingerprint IS NULL"""
        )
        return [{"id": int(r["id"]), "encrypted_reported_user_id": r["encrypted_reported_user_id"]}
                for r in rows]

    async def delete_legacy_moderation_report(self, report_id: int) -> None:
        await self.require_pool().execute(
            "DELETE FROM moderation_reports WHERE id=$1",
            report_id,
        )

    async def delete_legacy_route_v2(self, message_id: int) -> None:
        await self.require_pool().execute(
            "DELETE FROM reply_routes_v2 WHERE message_id=$1",
            message_id,
        )

    async def export_user_data(self, user_id: int) -> dict:
        pool = self.require_pool()
        user = await pool.fetchrow(
            "SELECT user_id,created_at,last_seen_at FROM app_users WHERE user_id=$1", user_id
        )
        if user is None:
            return {"user_id": user_id, "account": None}
        prefs = await self.get_user_preferences(user_id)
        conversations = await pool.fetch(
            """SELECT public_ref,status,category,priority,message_count,created_at,updated_at
               FROM conversations WHERE sender_user_id=$1 ORDER BY created_at""",
            user_id,
        )
        feedback = await pool.fetch(
            """SELECT rating,category,comment,status,created_at FROM user_feedback
               WHERE user_id=$1 ORDER BY created_at""",
            user_id,
        )
        referrals = await pool.fetch(
            """SELECT source_code,created_at FROM referrals
               WHERE referrer_user_id=$1 ORDER BY created_at""",
            user_id,
        )
        referred_by = await pool.fetchrow(
            "SELECT source_code,created_at FROM referrals WHERE referred_user_id=$1",
            user_id,
        )
        consents = await pool.fetch(
            "SELECT consent_type,enabled,updated_at FROM consent_records WHERE user_id=$1",
            user_id,
        )
        reports = await pool.fetch(
            "SELECT id,status,created_at FROM moderation_reports WHERE reporter_user_id=$1 ORDER BY created_at",
            user_id,
        )
        audit = await pool.fetch(
            "SELECT event_type,created_at FROM audit_events WHERE actor_user_id=$1 ORDER BY created_at",
            user_id,
        )
        price_alerts = await pool.fetch(
            "SELECT symbol,target_price,direction,enabled,created_at FROM price_alerts WHERE user_id=$1 ORDER BY created_at",
            user_id,
        )
        notifications = await self.user_notifications(user_id, 100)
        blocked = await pool.fetchval("SELECT EXISTS(SELECT 1 FROM user_blocks WHERE user_id=$1)", user_id)
        return {
            "user_id": user_id,
            "account": {"created_at": user["created_at"].isoformat(),
                        "last_seen_at": user["last_seen_at"].isoformat(),
                        "blocked": bool(blocked)},
            "preferences": prefs,
            "consents": [{"type": r["consent_type"], "enabled": bool(r["enabled"]),
                          "updated_at": r["updated_at"].isoformat()} for r in consents],
            "reports_submitted": [{"id": int(r["id"]), "status": r["status"],
                                   "created_at": r["created_at"].isoformat()} for r in reports],
            "audit_events": [{"event_type": r["event_type"], "created_at": r["created_at"].isoformat()}
                             for r in audit],
            "price_alerts": [{"symbol": r["symbol"], "target_price": str(r["target_price"]),
                              "direction": r["direction"], "enabled": bool(r["enabled"]),
                              "created_at": r["created_at"].isoformat()} for r in price_alerts],
            "referred_by": ({"source_code": referred_by["source_code"],
                             "created_at": referred_by["created_at"].isoformat()} if referred_by else None),
            "conversations": [{"ticket": r["public_ref"], "status": r["status"],
                               "category": r["category"], "priority": r["priority"],
                               "message_count": int(r["message_count"]),
                               "created_at": r["created_at"].isoformat(),
                               "updated_at": r["updated_at"].isoformat()} for r in conversations],
            "feedback": [{"rating": int(r["rating"]), "category": r["category"],
                          "comment": r["comment"], "status": r["status"],
                          "created_at": r["created_at"].isoformat()} for r in feedback],
            "referrals": [{"source_code": r["source_code"], "created_at": r["created_at"].isoformat()}
                          for r in referrals],
            "notifications": notifications,
            "message_content_note": "Message bodies and media are not stored by this service.",
        }

    async def erase_user_data(
        self, user_id: int, fingerprint: str,
        legacy_routes_v3: list[tuple[int, int]] | None = None,
        legacy_routes_v2: list[int] | None = None,
        legacy_reports: list[int] | None = None,
    ) -> bool:
        pool = self.require_pool()
        if await self.admin_role(user_id):
            return False
        async with pool.acquire() as conn:
            async with conn.transaction():
                for chat_id, message_id in legacy_routes_v3 or []:
                    await conn.execute(
                        "DELETE FROM reply_routes_v3 WHERE chat_id=$1 AND message_id=$2",
                        chat_id, message_id,
                    )
                for message_id in legacy_routes_v2 or []:
                    await conn.execute(
                        "DELETE FROM reply_routes_v2 WHERE message_id=$1",
                        message_id,
                    )
                for report_id in legacy_reports or []:
                    await conn.execute(
                        "DELETE FROM moderation_reports WHERE id=$1",
                        report_id,
                    )
                await conn.execute(
                    "DELETE FROM reply_routes_v3 WHERE chat_id=$1 OR sender_fingerprint=$2",
                    user_id, fingerprint,
                )
                await conn.execute(
                    """DELETE FROM message_events
                       WHERE sender_fingerprint=$1 OR recipient_fingerprint=$1""",
                    fingerprint,
                )
                await conn.execute("DELETE FROM rate_limit_events WHERE sender_fingerprint=$1", fingerprint)
                await conn.execute("DELETE FROM pending_recipients WHERE sender_user_id=$1", user_id)
                await conn.execute("DELETE FROM user_blocks WHERE user_id=$1", user_id)
                await conn.execute("DELETE FROM consent_records WHERE user_id=$1", user_id)
                await conn.execute("DELETE FROM audit_events WHERE actor_user_id=$1", user_id)
                await conn.execute(
                    """DELETE FROM moderation_reports
                       WHERE reporter_user_id=$1 OR reported_user_fingerprint=$2""",
                    user_id, fingerprint,
                )
                await conn.execute("DELETE FROM broadcast_deliveries WHERE recipient_user_id=$1", user_id)
                await conn.execute("DELETE FROM poll_deliveries WHERE recipient_user_id=$1", user_id)
                await conn.execute("DELETE FROM app_users WHERE user_id=$1", user_id)
                return True

    async def update_report_status(self, report_id: int, status: str) -> bool:
        result = await self.require_pool().execute(
            "UPDATE moderation_reports SET status=$2 WHERE id=$1 AND status='open'",
            report_id, status,
        )
        return result.endswith(" 1")
