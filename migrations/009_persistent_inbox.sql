-- Durable admin inbox. Message bodies are retained until the owner explicitly deletes them.
CREATE TABLE IF NOT EXISTS inbox_messages (
    id BIGSERIAL PRIMARY KEY,
    encrypted_sender_id TEXT NOT NULL,
    telegram_message_id BIGINT NOT NULL,
    admin_copy_message_id BIGINT NOT NULL,
    content_type TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS inbox_messages_received_idx
    ON inbox_messages (received_at DESC, id DESC);
