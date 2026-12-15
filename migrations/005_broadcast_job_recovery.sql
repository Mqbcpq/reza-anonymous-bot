-- Add a heartbeat so jobs interrupted by worker restarts can be reclaimed.
ALTER TABLE broadcast_jobs
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now();
CREATE INDEX IF NOT EXISTS broadcast_jobs_recovery_idx
    ON broadcast_jobs(status, updated_at);
