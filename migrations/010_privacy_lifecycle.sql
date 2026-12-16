-- Privacy lifecycle: tag current reply routes and allow verified self-service erasure.
ALTER TABLE reply_routes_v3
    ADD COLUMN IF NOT EXISTS sender_fingerprint CHAR(64);
CREATE INDEX IF NOT EXISTS reply_routes_v3_sender_fingerprint_idx
    ON reply_routes_v3(sender_fingerprint) WHERE sender_fingerprint IS NOT NULL;

ALTER TABLE moderation_reports
    ADD COLUMN IF NOT EXISTS reported_user_fingerprint CHAR(64);
CREATE INDEX IF NOT EXISTS moderation_reports_reported_fingerprint_idx
    ON moderation_reports(reported_user_fingerprint) WHERE reported_user_fingerprint IS NOT NULL;
