-- Additive broadcast delivery tracking. Does not alter or delete legacy data.
CREATE TABLE IF NOT EXISTS broadcast_deliveries (
    id BIGSERIAL PRIMARY KEY,
    job_id BIGINT NOT NULL REFERENCES broadcast_jobs(id) ON DELETE CASCADE,
    recipient_user_id BIGINT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','sent','failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error_code VARCHAR(40),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(job_id, recipient_user_id)
);
CREATE INDEX IF NOT EXISTS broadcast_deliveries_queue_idx
ON broadcast_deliveries(status, updated_at);
