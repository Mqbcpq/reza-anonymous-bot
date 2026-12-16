-- Durable, per-recipient Telegram poll delivery.
CREATE TABLE IF NOT EXISTS poll_jobs (
    id BIGSERIAL PRIMARY KEY,
    created_by BIGINT NOT NULL,
    question VARCHAR(300) NOT NULL,
    options JSONB NOT NULL,
    is_anonymous BOOLEAN NOT NULL DEFAULT TRUE,
    status TEXT NOT NULL DEFAULT 'queued'
      CHECK (status IN ('queued','processing','sent','failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS poll_jobs_queue_idx ON poll_jobs(status,created_at);
CREATE TABLE IF NOT EXISTS poll_deliveries (
    id BIGSERIAL PRIMARY KEY,
    poll_job_id BIGINT NOT NULL REFERENCES poll_jobs(id) ON DELETE CASCADE,
    recipient_user_id BIGINT NOT NULL,
    telegram_poll_id TEXT,
    status TEXT NOT NULL DEFAULT 'queued'
      CHECK (status IN ('queued','sent','failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error_code VARCHAR(40),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(poll_job_id,recipient_user_id)
);
CREATE INDEX IF NOT EXISTS poll_deliveries_queue_idx ON poll_deliveries(status,updated_at);
