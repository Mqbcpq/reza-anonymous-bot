-- Aggregate group activity points; no message text is retained.
CREATE TABLE IF NOT EXISTS bot_group_points (
    chat_id BIGINT NOT NULL REFERENCES bot_groups(chat_id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL,
    points BIGINT NOT NULL DEFAULT 0,
    last_active_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY(chat_id,user_id)
);
CREATE INDEX IF NOT EXISTS bot_group_points_leaderboard_idx
    ON bot_group_points(chat_id,points DESC);