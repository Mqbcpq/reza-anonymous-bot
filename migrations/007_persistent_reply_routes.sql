-- Keep reply routing metadata until explicitly removed; NULL means no expiry.
ALTER TABLE reply_routes_v3
    ALTER COLUMN expires_at DROP NOT NULL;
UPDATE reply_routes_v3
SET expires_at = NULL;
DROP INDEX IF EXISTS reply_routes_v3_expiry_idx;
