from pathlib import Path


def test_conversation_migration_is_additive_and_metadata_only():
    migration = Path("migrations/006_conversation_core.sql").read_text(encoding="utf-8")
    required = (
        "CREATE TABLE IF NOT EXISTS conversations",
        "CREATE TABLE IF NOT EXISTS conversation_events",
        "CREATE TABLE IF NOT EXISTS user_preferences",
        "CREATE TABLE IF NOT EXISTS saved_replies",
        "CREATE TABLE IF NOT EXISTS notification_outbox",
        "WHERE status IN ('open','pending')",
        "CHECK (status IN ('open','pending','resolved','closed'))",
        "CHECK (priority IN ('low','normal','high','urgent'))",
    )
    for fragment in required:
        assert fragment in migration
    # Message bodies and Telegram media are intentionally not part of this schema.
    assert "message_body" not in migration
    assert "file_id" not in migration
    assert "media_url" not in migration


def test_conversation_tracking_is_exposed_without_message_content():
    db_source = Path("core/db.py").read_text(encoding="utf-8")
    bot_source = Path("apps/bot/main.py").read_text(encoding="utf-8")
    assert "record_inbound_conversation_message" in db_source
    assert "user_latest_conversation" in db_source
    assert 'Command("ticket")' in bot_source
    assert "🎫 پیگیری:" in bot_source


def test_announcement_preferences_default_to_existing_broadcast_audience():
    worker_source = Path("apps/worker/broadcast.py").read_text(encoding="utf-8")
    bot_source = Path("apps/bot/main.py").read_text(encoding="utf-8")
    assert "COALESCE(p.announcement_opt_out, FALSE)=FALSE" in worker_source
    assert 'Command("preferences")' in bot_source
    assert 'Command("announcements")' in bot_source
    assert "set_announcement_opt_out" in Path("core/db.py").read_text(encoding="utf-8")


def test_admin_conversation_queue_and_update_are_protected():
    api_source = Path("apps/api/main.py").read_text(encoding="utf-8")
    assert '"/admin/conversations"' in api_source
    assert '"/admin/conversations/{public_ref}/update"' in api_source
    assert "require_dashboard_admin" in api_source
    assert "At least one field must be provided" in api_source


def test_owner_reply_updates_ticket_state():
    db_source = Path("core/db.py").read_text(encoding="utf-8")
    bot_source = Path("apps/bot/main.py").read_text(encoding="utf-8")
    assert "mark_conversation_replied" in db_source
    assert "'admin_replied'" in db_source
    assert "await db.mark_conversation_replied(" in bot_source
