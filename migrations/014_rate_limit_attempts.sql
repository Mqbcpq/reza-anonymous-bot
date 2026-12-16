-- Count inbound attempts independently of successful message forwarding.
CREATE TABLE IF NOT EXISTS rate_limit_events (
    id BIGSERIAL PRIMARY KEY,
    sender_fingerprint CHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS rate_limit_events_sender_time_idx
    ON rate_limit_events(sender_fingerprint,created_at DESC);
