-- Ultimate Edition Phase 1: metadata-only support conversations.
-- Additive and safe to apply more than once; no message bodies or media are stored.
CREATE TABLE IF NOT EXISTS conversations (
 id BIGSERIAL PRIMARY KEY,
 public_ref VARCHAR(16) NOT NULL UNIQUE,
 sender_user_id BIGINT NOT NULL REFERENCES app_users(user_id) ON DELETE CASCADE,
 recipient_user_id BIGINT NOT NULL,
 status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','pending','resolved','closed')),
 category VARCHAR(40) NOT NULL DEFAULT 'general',
 priority TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low','normal','high','urgent')),
 assigned_admin_id BIGINT,
 message_count INTEGER NOT NULL DEFAULT 0 CHECK (message_count >= 0),
 last_route_message_id BIGINT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 last_message_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 resolved_at TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS conversations_one_active_per_sender_idx
 ON conversations(sender_user_id, recipient_user_id) WHERE status IN ('open','pending');
CREATE INDEX IF NOT EXISTS conversations_status_updated_idx ON conversations(status, updated_at DESC);
CREATE INDEX IF NOT EXISTS conversations_sender_updated_idx ON conversations(sender_user_id, updated_at DESC);
CREATE TABLE IF NOT EXISTS conversation_events (
 id BIGSERIAL PRIMARY KEY,
 conversation_id BIGINT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
 event_type VARCHAR(40) NOT NULL,
 message_type VARCHAR(24),
 route_message_id BIGINT,
 actor_user_id BIGINT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversation_events_conversation_time_idx ON conversation_events(conversation_id, created_at DESC);
CREATE TABLE IF NOT EXISTS user_preferences (
 user_id BIGINT PRIMARY KEY REFERENCES app_users(user_id) ON DELETE CASCADE,
 language VARCHAR(8) NOT NULL DEFAULT 'fa' CHECK (language IN ('fa','en')),
 announcement_opt_out BOOLEAN NOT NULL DEFAULT FALSE,
 reply_notifications BOOLEAN NOT NULL DEFAULT TRUE,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS saved_replies (
 id BIGSERIAL PRIMARY KEY,
 owner_user_id BIGINT NOT NULL,
 shortcut VARCHAR(32) NOT NULL,
 title VARCHAR(80) NOT NULL,
 body TEXT NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(owner_user_id, shortcut)
);
CREATE TABLE IF NOT EXISTS notification_outbox (
 id BIGSERIAL PRIMARY KEY,
 user_id BIGINT NOT NULL REFERENCES app_users(user_id) ON DELETE CASCADE,
 notification_type VARCHAR(40) NOT NULL,
 payload JSONB NOT NULL DEFAULT '{}'::jsonb,
 idempotency_key VARCHAR(120) NOT NULL UNIQUE,
 status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','processing','sent','failed')),
 attempts INTEGER NOT NULL DEFAULT 0,
 available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS notification_outbox_queue_idx ON notification_outbox(status, available_at, id);
