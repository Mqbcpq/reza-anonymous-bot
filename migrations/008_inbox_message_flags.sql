-- Admin inbox organization: favorite and archive flags for received messages.
CREATE TABLE IF NOT EXISTS inbox_message_flags (
    chat_id BIGINT NOT NULL,
    message_id BIGINT NOT NULL,
    flag TEXT NOT NULL CHECK (flag IN ('favorite', 'archived')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (chat_id, message_id, flag)
);
CREATE INDEX IF NOT EXISTS inbox_message_flags_recent_idx
    ON inbox_message_flags (chat_id, flag, created_at DESC);
