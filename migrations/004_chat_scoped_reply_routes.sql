-- Reply message IDs are scoped to a chat by Telegram; avoid collisions across users.
CREATE TABLE IF NOT EXISTS reply_routes_v3 (
    chat_id BIGINT NOT NULL,
    message_id BIGINT NOT NULL,
    encrypted_sender_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY(chat_id, message_id)
);
CREATE INDEX IF NOT EXISTS reply_routes_v3_expiry_idx ON reply_routes_v3(expires_at);
