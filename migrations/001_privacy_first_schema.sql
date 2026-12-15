-- Additive schema only. Existing legacy tables are intentionally untouched.
CREATE TABLE IF NOT EXISTS app_users (
    user_id BIGINT PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS consent_records (
    user_id BIGINT NOT NULL REFERENCES app_users(user_id) ON DELETE CASCADE,
    consent_type TEXT NOT NULL CHECK (consent_type IN ('anonymous','broadcast')),
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY(user_id, consent_type)
);
CREATE TABLE IF NOT EXISTS user_blocks (
    user_id BIGINT PRIMARY KEY,
    reason_code TEXT NOT NULL DEFAULT 'moderation',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS reply_routes_v2 (
    message_id BIGINT PRIMARY KEY,
    encrypted_sender_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS reply_routes_v2_expiry_idx ON reply_routes_v2(expires_at);
CREATE TABLE IF NOT EXISTS message_events (
    id BIGSERIAL PRIMARY KEY,
    sender_fingerprint CHAR(64) NOT NULL,
    recipient_fingerprint CHAR(64) NOT NULL,
    route_message_id BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS message_events_sender_time_idx ON message_events(sender_fingerprint, created_at DESC);
CREATE TABLE IF NOT EXISTS pending_recipients (
    sender_user_id BIGINT PRIMARY KEY,
    recipient_user_id BIGINT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS pending_recipients_expiry_idx ON pending_recipients(expires_at);
CREATE TABLE IF NOT EXISTS audit_events (
    id BIGSERIAL PRIMARY KEY,
    actor_user_id BIGINT,
    event_type VARCHAR(80) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS broadcast_channels (
    channel_id BIGINT PRIMARY KEY,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS broadcast_jobs (
    id BIGSERIAL PRIMARY KEY,
    channel_id BIGINT NOT NULL,
    source_message_id BIGINT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','processing','sent','failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(channel_id, source_message_id)
);
CREATE TABLE IF NOT EXISTS market_snapshots (
    id BIGSERIAL PRIMARY KEY,
    symbol TEXT NOT NULL,
    currency TEXT NOT NULL,
    price NUMERIC(24,8) NOT NULL,
    source TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS market_snapshots_symbol_time_idx ON market_snapshots(symbol, observed_at DESC);
CREATE TABLE IF NOT EXISTS price_alerts (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES app_users(user_id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    target_price NUMERIC(24,8) NOT NULL,
    direction TEXT NOT NULL CHECK(direction IN ('above','below')),
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
