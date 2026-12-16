ALTER TABLE conversations
    ADD COLUMN IF NOT EXISTS automation_triggered_at TIMESTAMPTZ;
