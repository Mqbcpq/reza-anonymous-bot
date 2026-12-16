-- User notification center and explicit referral attribution.
ALTER TABLE notification_outbox
    ADD COLUMN IF NOT EXISTS read_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS notification_outbox_user_unread_idx
    ON notification_outbox(user_id,created_at DESC) WHERE read_at IS NULL;

CREATE TABLE IF NOT EXISTS referrals (
    id BIGSERIAL PRIMARY KEY,
    referrer_user_id BIGINT NOT NULL REFERENCES app_users(user_id) ON DELETE CASCADE,
    referred_user_id BIGINT NOT NULL UNIQUE REFERENCES app_users(user_id) ON DELETE CASCADE,
    source_code VARCHAR(32) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (referrer_user_id <> referred_user_id)
);
CREATE INDEX IF NOT EXISTS referrals_referrer_time_idx
    ON referrals(referrer_user_id,created_at DESC);
