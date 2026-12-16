-- Allowlisted, metadata-only support automations. Actions never replay or retain message bodies.
CREATE TABLE IF NOT EXISTS automation_rules (
    id BIGSERIAL PRIMARY KEY,
    trigger_type TEXT NOT NULL CHECK (trigger_type IN ('new_ticket')),
    message_type VARCHAR(24),
    action_type TEXT NOT NULL CHECK (action_type IN ('set_priority','set_category','notify_admins')),
    action_value VARCHAR(40) NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_by BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS automation_rules_trigger_idx
    ON automation_rules(trigger_type,message_type) WHERE enabled=TRUE;
