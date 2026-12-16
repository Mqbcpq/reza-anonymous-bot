INSERT INTO bot_settings(setting_key,setting_value)
VALUES ('identity_notice_version','2'::jsonb)
ON CONFLICT(setting_key) DO NOTHING;
