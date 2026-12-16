-- Ultimate Edition Phase 2/3 foundations: admin roles, scheduled announcements,
-- polls, feedback, settings and operational heartbeats.
CREATE TABLE IF NOT EXISTS admin_accounts (
    telegram_user_id BIGINT PRIMARY KEY,
    email TEXT UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('owner','supervisor','support_agent','analyst')),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by BIGINT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS admin_accounts_one_owner_idx
    ON admin_accounts(role) WHERE role='owner' AND active=TRUE;

CREATE TABLE IF NOT EXISTS scheduled_announcements (
    id BIGSERIAL PRIMARY KEY,
    created_by BIGINT NOT NULL,
    source_chat_id BIGINT NOT NULL,
    source_message_id BIGINT NOT NULL,
    scheduled_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued'
      CHECK (status IN ('queued','processing','sent','cancelled','failed')),
    broadcast_job_id BIGINT REFERENCES broadcast_jobs(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at TIMESTAMPTZ,
    UNIQUE(source_chat_id, source_message_id)
);
CREATE INDEX IF NOT EXISTS scheduled_announcements_due_idx
    ON scheduled_announcements(status, scheduled_at);

CREATE TABLE IF NOT EXISTS polls (
    id BIGSERIAL PRIMARY KEY,
    telegram_poll_id TEXT NOT NULL UNIQUE,
    creator_user_id BIGINT NOT NULL,
    question TEXT NOT NULL,
    options JSONB NOT NULL,
    is_anonymous BOOLEAN NOT NULL DEFAULT TRUE,
    is_closed BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS user_feedback (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES app_users(user_id) ON DELETE CASCADE,
    rating SMALLINT CHECK (rating BETWEEN 1 AND 5),
    category VARCHAR(32) NOT NULL DEFAULT 'general',
    comment VARCHAR(500),
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','reviewed','archived')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS user_feedback_created_idx ON user_feedback(created_at DESC);

CREATE TABLE IF NOT EXISTS bot_settings (
    setting_key VARCHAR(64) PRIMARY KEY,
    setting_value JSONB NOT NULL,
    updated_by BIGINT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO bot_settings(setting_key, setting_value)
VALUES ('maintenance_mode', 'false'::jsonb)
ON CONFLICT(setting_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS worker_heartbeats (
    worker_name VARCHAR(64) PRIMARY KEY,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    details JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE TABLE IF NOT EXISTS admin_notifications (
    id BIGSERIAL PRIMARY KEY,
    admin_user_id BIGINT NOT NULL REFERENCES admin_accounts(telegram_user_id) ON DELETE CASCADE,
    notification_type VARCHAR(40) NOT NULL,
    summary VARCHAR(240) NOT NULL,
    read_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS admin_notifications_unread_idx
    ON admin_notifications(admin_user_id, created_at DESC) WHERE read_at IS NULL;
