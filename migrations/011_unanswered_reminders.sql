-- Track reminders for open support conversations without storing message content.
ALTER TABLE conversations
    ADD COLUMN IF NOT EXISTS last_reminder_at TIMESTAMPTZ;
CREATE TABLE IF NOT EXISTS unanswered_reminders (
    id BIGSERIAL PRIMARY KEY,
    conversation_id BIGINT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    reminder_day DATE NOT NULL DEFAULT CURRENT_DATE,
    sent_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(conversation_id,reminder_day)
);
CREATE INDEX IF NOT EXISTS unanswered_reminders_sent_idx
    ON unanswered_reminders(sent_at DESC);
