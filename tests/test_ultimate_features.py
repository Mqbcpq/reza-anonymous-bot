from pathlib import Path


def test_operations_migration_adds_rbac_scheduling_feedback_and_health():
    sql = Path("migrations/007_ultimate_operations.sql").read_text(encoding="utf-8")
    for fragment in (
        "CREATE TABLE IF NOT EXISTS admin_accounts",
        "CREATE TABLE IF NOT EXISTS scheduled_announcements",
        "CREATE TABLE IF NOT EXISTS polls",
        "CREATE TABLE IF NOT EXISTS user_feedback",
        "CREATE TABLE IF NOT EXISTS bot_settings",
        "CREATE TABLE IF NOT EXISTS worker_heartbeats",
        "CREATE TABLE IF NOT EXISTS admin_notifications",
        "CHECK (role IN ('owner','supervisor','support_agent','analyst'))",
    ):
        assert fragment in sql


def test_saved_replies_feedback_and_scheduling_commands_are_registered():
    bot = Path("apps/bot/main.py").read_text(encoding="utf-8")
    db = Path("core/db.py").read_text(encoding="utf-8")
    worker = Path("apps/worker/broadcast.py").read_text(encoding="utf-8")
    for command in ('Command("saved")', 'Command("schedule")', 'Command("feedback")',
                    'Command("maintenance")', 'Command("language")', 'Command("stop")'):
        assert command in bot
    for method in ("save_reply", "list_saved_replies", "delete_saved_reply",
                   "enqueue_scheduled_announcement", "add_feedback", "set_maintenance_mode"):
        assert f"def {method}" in db
    assert "dispatch_due_announcements" in worker
    assert "sync_scheduled_announcements" in worker
    assert "worker_heartbeats" in worker


def test_admin_operations_api_and_csv_export_are_available():
    api = Path("apps/api/main.py").read_text(encoding="utf-8")
    for route in ('"/admin/analytics"', '"/admin/feedback"', '"/admin/health"',
                  '"/admin/scheduled-announcements"', '"/admin/conversations/export.csv"'):
        assert route in api
    assert 'value[:1] in {"=", "+", "-", "@", "\\t", "\\r"}' in api
    assert "Content-Disposition" in api


def test_migration_runner_defaults_to_dry_run_and_uses_lock_and_transactions():
    runner = Path("scripts/migrate.py").read_text(encoding="utf-8")
    assert 'parser.add_argument("--apply", action="store_true"' in runner
    assert "pg_advisory_lock" in runner
    assert "async with conn.transaction()" in runner
    assert "schema_migrations" in runner


def test_poll_delivery_is_durable_anonymous_and_respects_opt_out():
    migration = Path("migrations/008_poll_delivery.sql").read_text(encoding="utf-8")
    worker = Path("apps/worker/broadcast.py").read_text(encoding="utf-8")
    bot = Path("apps/bot/main.py").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS poll_jobs" in migration
    assert "CREATE TABLE IF NOT EXISTS poll_deliveries" in migration
    assert "COALESCE(p.announcement_opt_out,FALSE)=FALSE" in worker
    assert "bot.send_poll(" in worker
    assert "is_anonymous=bool(row[\"is_anonymous\"])" in worker
    assert 'Command("poll")' in bot
    assert 'Command("polls")' in bot


def test_multi_admin_delivery_has_explicit_updated_identity_notice():
    db = Path("core/db.py").read_text(encoding="utf-8")
    bot = Path("apps/bot/main.py").read_text(encoding="utf-8")
    assert "identity_notice_seen" in db
    assert 'event_type = f"identity_notice_v{version}_seen"' in db
    assert 'identity_notice_v{await db.current_identity_notice_version()}_seen' in bot
    assert "active_admin_ids" in db
    assert "مدیران پشتیبانی مجاز" in bot
    assert "admin_message_delivery_failed" in bot
    assert 'Command("admin_add")' in bot
    assert 'Command("admin_remove")' in bot


def test_dashboard_includes_operations_and_poll_widgets():
    page = Path("dashboard/src/app/page.tsx").read_text(encoding="utf-8")
    admin_api = Path("dashboard/src/server/admin-api.ts").read_text(encoding="utf-8")
    assert 'getAdminData<{ items: Poll[] }>("polls")' in page
    assert "نظرسنجی‌ها" in page
    assert "سلامت سرویس‌ها" in page
    assert '"polls"' in admin_api


def test_user_notification_center_and_referral_attribution_are_opt_in():
    migration = Path("migrations/009_user_notifications_referrals.sql").read_text(encoding="utf-8")
    bot = Path("apps/bot/main.py").read_text(encoding="utf-8")
    db = Path("core/db.py").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS referrals" in migration
    assert "ADD COLUMN IF NOT EXISTS read_at" in migration
    for command in ('Command("notifications")', 'Command("profile")',
                    'Command("referral")', 'Command("reply_notifications")'):
        assert command in bot
    for method in ("user_notifications", "mark_notifications_read", "record_referral",
                   "referral_count", "add_notification"):
        assert f"def {method}" in db


def test_dashboard_rbac_checks_identity_and_role():
    api = Path("apps/api/main.py").read_text(encoding="utf-8")
    auth = Path("dashboard/auth.ts").read_text(encoding="utf-8")
    actions = Path("dashboard/src/server/actions.ts").read_text(encoding="utf-8")
    assert 'Header(alias="X-Admin-Email")' in api
    assert "dashboard_admin_by_email" in api
    assert "require_dashboard_support" in api
    assert "require_dashboard_supervisor" in api
    assert "require_dashboard_owner" in api
    assert "ADMIN_EMAILS" in auth
    assert '"X-Admin-Email": session.user.email ?? ""' in actions
    assert actions.count("Authorization:") == actions.count("X-Admin-Email")


def test_personal_data_export_and_erasure_cover_legacy_encrypted_routes():
    migration = Path("migrations/010_privacy_lifecycle.sql").read_text(encoding="utf-8")
    db = Path("core/db.py").read_text(encoding="utf-8")
    bot = Path("apps/bot/main.py").read_text(encoding="utf-8")
    assert "sender_fingerprint" in migration
    assert "reported_user_fingerprint" in migration
    for method in ("export_user_data", "erase_user_data", "legacy_reply_routes_v3",
                   "legacy_reply_routes_v2", "legacy_moderation_reports"):
        assert f"def {method}" in db
    assert 'Command("data_export")' in bot
    assert 'Command("delete_data")' in bot
    # Legacy encrypted rows are decrypted only to identify matching records;
    # deletion is then performed atomically by erase_user_data.
    assert "legacy_reply_routes_v3()" in bot
    assert "legacy_reply_routes_v2()" in bot
    assert "legacy_moderation_reports()" in bot
    assert "erase_user_data(" in bot
    assert "DELETE FROM reply_routes_v3 WHERE chat_id=$1 AND message_id=$2" in db
    assert "DELETE FROM reply_routes_v2 WHERE message_id=$1" in db
    assert "DELETE FROM moderation_reports WHERE id=$1" in db


def test_unanswered_ticket_reminders_are_deduplicated_and_audited():
    migration = Path("migrations/011_unanswered_reminders.sql").read_text(encoding="utf-8")
    worker = Path("apps/worker/broadcast.py").read_text(encoding="utf-8")
    db = Path("core/db.py").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS unanswered_reminders" in migration
    assert "UNIQUE(conversation_id,reminder_day)" in migration
    assert "send_unanswered_reminders" in worker
    assert "last_message_at <= now()-interval '24 hours'" in worker
    assert "last_reminder_at=now()" in worker
    assert "status='open'" in db


def test_queued_deliveries_recheck_opt_out_before_sending():
    migration = Path("migrations/012_respect_live_opt_out.sql").read_text(encoding="utf-8")
    worker = Path("apps/worker/broadcast.py").read_text(encoding="utf-8")
    assert "CHECK (status IN ('queued','sent','failed','skipped'))" in migration
    assert worker.count("SELECT announcement_opt_out FROM user_preferences WHERE user_id=$1") >= 2
    assert "user_opted_out" in worker


def test_anti_spam_rate_limit_is_configurable_and_bounded():
    migration = Path("migrations/013_rate_limit_settings.sql").read_text(encoding="utf-8")
    db = Path("core/db.py").read_text(encoding="utf-8")
    bot = Path("apps/bot/main.py").read_text(encoding="utf-8")
    assert "rate_limit_per_hour" in migration
    assert "get_rate_limit" in db and "set_rate_limit" in db
    assert "max(1, min(500, int(value)))" in db
    assert 'Command("rate_limit")' in bot


def test_rate_limit_counts_failed_attempts_and_erasure_cleans_them():
    migration = Path("migrations/014_rate_limit_attempts.sql").read_text(encoding="utf-8")
    db = Path("core/db.py").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS rate_limit_events" in migration
    assert "INSERT INTO rate_limit_events(sender_fingerprint)" in db
    assert "DELETE FROM rate_limit_events WHERE sender_fingerprint=$1" in db


def test_worker_applies_documented_metadata_retention_windows():
    worker = Path("apps/worker/broadcast.py").read_text(encoding="utf-8")
    for interval in ("7 days", "90 days", "180 days", "365 days"):
        assert interval in worker
    assert "last_retention_cleanup" in worker


def test_staging_mode_blocks_live_delivery_paths():
    config = Path("core/config.py").read_text(encoding="utf-8")
    bot = Path("apps/bot/main.py").read_text(encoding="utf-8")
    worker = Path("apps/worker/broadcast.py").read_text(encoding="utf-8")
    api = Path("apps/api/main.py").read_text(encoding="utf-8")
    assert "staging_mode: bool = False" in config
    assert "ارسال عمومی در حالت آزمایشی غیرفعال است" in bot
    assert "if settings.staging_mode:" in worker
    assert '"staging_mode": settings.staging_mode' in api


def test_ticket_assignment_and_search_are_role_protected():
    api = Path("apps/api/main.py").read_text(encoding="utf-8")
    db = Path("core/db.py").read_text(encoding="utf-8")
    page = Path("dashboard/src/app/page.tsx").read_text(encoding="utf-8")
    actions = Path("dashboard/src/server/actions.ts").read_text(encoding="utf-8")
    assert '"/admin/conversations/{public_ref}/assign"' in api
    assert "require_dashboard_supervisor" in api
    assert "assign_conversation" in db
    assert "assigned_admin_id" in db
    assert "assignConversation" in page
    assert "Conversation assignment failed" in actions


def test_dashboard_ticket_search_and_filters_are_wired_to_api():
    page = Path("dashboard/src/app/page.tsx").read_text(encoding="utf-8")
    helper = Path("dashboard/src/server/admin-api.ts").read_text(encoding="utf-8")
    api = Path("apps/api/main.py").read_text(encoding="utf-8")
    assert 'name="q"' in page
    assert 'name="status"' in page
    assert 'name="priority"' in page
    assert "query?.forEach" in helper
    assert "q: str | None" in api


def test_automation_rules_are_allowlisted_and_metadata_only():
    migration = Path("migrations/015_metadata_automation.sql").read_text(encoding="utf-8")
    db = Path("core/db.py").read_text(encoding="utf-8")
    bot = Path("apps/bot/main.py").read_text(encoding="utf-8")
    api = Path("apps/api/main.py").read_text(encoding="utf-8")
    assert "CHECK (trigger_type IN ('new_ticket'))" in migration
    assert "CHECK (action_type IN ('set_priority','set_category','notify_admins'))" in migration
    assert "apply_ticket_automation" in db
    assert 'Command("automation")' in bot
    assert '"/admin/automation"' in api


def test_ticket_automation_claim_is_idempotent():
    migration = Path("migrations/016_automation_idempotency.sql").read_text(encoding="utf-8")
    db = Path("core/db.py").read_text(encoding="utf-8")
    assert "automation_triggered_at" in migration
    assert "WHERE id=$1 AND automation_triggered_at IS NULL" in db


def test_sender_disclosure_version_increments_when_admin_roster_changes():
    migration = Path("migrations/017_identity_notice_versions.sql").read_text(encoding="utf-8")
    db = Path("core/db.py").read_text(encoding="utf-8")
    bot = Path("apps/bot/main.py").read_text(encoding="utf-8")
    assert "identity_notice_version" in migration
    assert "current_identity_notice_version" in db
    assert "identity_notice_v{await db.current_identity_notice_version()}_seen" in bot
    assert db.count("identity_notice_version','3'::jsonb") >= 2


def test_legacy_unsubscribe_command_performs_a_real_opt_out():
    bot = Path("apps/bot/main.py").read_text(encoding="utf-8")
    handler = bot.split('@dp.message(Command("unsubscribe"))', 1)[1].split('@dp.message', 1)[0]
    assert "set_announcement_opt_out(message.from_user.id, True)" in handler
    assert 'add_audit(message.from_user.id, "announcement_opt_out")' in handler
    assert "این دستور دیگر فعال نیست" not in handler
