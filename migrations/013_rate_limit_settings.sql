INSERT INTO bot_settings(setting_key,setting_value)
VALUES ('rate_limit_per_hour','20'::jsonb)
ON CONFLICT(setting_key) DO NOTHING;
