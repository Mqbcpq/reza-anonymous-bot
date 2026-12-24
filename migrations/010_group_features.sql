-- Per-group configuration and aggregate telemetry. Never persist group message bodies.
CREATE TABLE IF NOT EXISTS bot_groups (
    chat_id BIGINT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    feature_flags JSONB NOT NULL DEFAULT '{}'::jsonb,
    message_count BIGINT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS bot_group_events (
    chat_id BIGINT NOT NULL REFERENCES bot_groups(chat_id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    event_date DATE NOT NULL DEFAULT CURRENT_DATE,
    event_count BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY(chat_id,event_type,event_date)
);
CREATE INDEX IF NOT EXISTS bot_group_events_date_idx ON bot_group_events(event_date DESC);

CREATE TABLE IF NOT EXISTS bot_group_warnings (
    id BIGSERIAL PRIMARY KEY,
    chat_id BIGINT NOT NULL REFERENCES bot_groups(chat_id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS bot_group_warnings_lookup_idx
    ON bot_group_warnings(chat_id,user_id,created_at DESC);
