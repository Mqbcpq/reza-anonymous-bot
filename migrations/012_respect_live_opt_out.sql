-- Let users opt out even after an announcement or poll has been queued.
ALTER TABLE broadcast_deliveries
    DROP CONSTRAINT IF EXISTS broadcast_deliveries_status_check;
ALTER TABLE broadcast_deliveries
    ADD CONSTRAINT broadcast_deliveries_status_check
    CHECK (status IN ('queued','sent','failed','skipped'));

ALTER TABLE poll_deliveries
    DROP CONSTRAINT IF EXISTS poll_deliveries_status_check;
ALTER TABLE poll_deliveries
    ADD CONSTRAINT poll_deliveries_status_check
    CHECK (status IN ('queued','sent','failed','skipped'));
