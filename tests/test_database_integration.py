import asyncio
from datetime import datetime, timedelta, timezone

from core.config import Settings
from core.db import Database


def test_all_migrations_and_ultimate_database_workflows():
    async def scenario():
        settings = Settings()
        db = Database(settings)
        await db.connect()
        owner_id = settings.admin_id
        sender_id = 2000000002
        invitee_id = 2000000003
        support_admin_id = 2000000004
        try:
            versions = await db.require_pool().fetch("SELECT version FROM schema_migrations ORDER BY version")
            assert len(versions) == 17

            await db.ensure_owner_admin(owner_id, settings.admin_email)
            assert await db.admin_role(owner_id) == "owner"
            initial_notice_version = await db.current_identity_notice_version()
            assert initial_notice_version >= 3
            await db.ensure_user(sender_id)
            await db.ensure_user(invitee_id)
            assert await db.add_admin(support_admin_id, "support_agent", owner_id)
            assert await db.admin_role(support_admin_id) == "support_agent"
            assert await db.current_identity_notice_version() == initial_notice_version + 1
            assert await db.identity_notice_seen(sender_id) is False
            await db.add_audit(sender_id, f"identity_notice_v{await db.current_identity_notice_version()}_seen")
            assert await db.identity_notice_seen(sender_id) is True
            assert await db.set_admin_email(support_admin_id, "support@example.invalid")
            mapped = await db.dashboard_admin_by_email("support@example.invalid")
            assert mapped and mapped["role"] == "support_agent"

            await db.set_user_language(sender_id, "en")
            await db.set_announcement_opt_out(sender_id, True)
            await db.set_reply_notifications(sender_id, False)
            prefs = await db.get_user_preferences(sender_id)
            assert prefs == {"language": "en", "announcement_opt_out": True, "reply_notifications": False}

            await db.save_reply(owner_id, "welcome", "Welcome", "Thanks for contacting support.")
            assert (await db.get_saved_reply(owner_id, "welcome"))["body"].startswith("Thanks")
            assert len(await db.list_saved_replies(owner_id)) == 1

            ticket = await db.record_inbound_conversation_message(sender_id, owner_id, 7788, "text")
            assert ticket.startswith("RZ-")
            latest = await db.user_latest_conversation(sender_id)
            assert latest and latest["public_ref"] == ticket
            assert latest["message_count"] == 1
            assert await db.update_conversation(ticket, status="pending", priority="high", category="support")
            await db.mark_conversation_replied(sender_id, owner_id, owner_id)
            assert (await db.user_latest_conversation(sender_id))["status"] == "pending"
            assert len(await db.dashboard_conversations()) == 1
            assert len(await db.dashboard_conversations(query=ticket, priority="high", category="supp")) == 1
            assert await db.assign_conversation(ticket, support_admin_id, owner_id)
            assert (await db.dashboard_conversations())[0]["assigned_admin_id"] == support_admin_id
            assert await db.remove_admin(support_admin_id)
            assert await db.identity_notice_seen(sender_id) is False
            assert (await db.dashboard_conversations())[0]["assigned_admin_id"] is None
            rule_id = await db.add_automation_rule(owner_id, "set_priority", "urgent", "voice")
            assert rule_id > 0
            assert await db.apply_ticket_automation(ticket, "voice") == 1
            assert await db.apply_ticket_automation(ticket, "voice") == 0
            assert (await db.user_latest_conversation(sender_id))["priority"] == "urgent"
            assert (await db.list_automation_rules())[0]["id"] == rule_id
            assert await db.delete_automation_rule(rule_id)

            feedback_id = await db.add_feedback(sender_id, 5, "Helpful response")
            assert feedback_id > 0
            assert len(await db.dashboard_feedback()) == 1
            analytics = await db.dashboard_analytics(30)
            assert analytics["totals"]["feedback"] == 1

            await db.add_notification(sender_id, "support_reply", {"ticket": ticket}, "integration-reply-1")
            assert len(await db.user_notifications(sender_id)) == 1
            assert await db.mark_notifications_read(sender_id) == 1

            assert await db.record_referral(sender_id, invitee_id, f"ref_{sender_id}")
            assert await db.referral_count(sender_id) == 1

            schedule_id = await db.enqueue_scheduled_announcement(
                owner_id, owner_id, 8899, datetime.now(timezone.utc) + timedelta(hours=2)
            )
            assert schedule_id is not None
            assert await db.cancel_scheduled_announcement(schedule_id, owner_id)

            poll_id = await db.enqueue_poll(owner_id, "Choose one", ["A", "B"])
            assert poll_id > 0
            assert (await db.dashboard_polls())[0]["id"] == poll_id

            await db.worker_heartbeat("integration-test")
            assert await db.require_pool().fetchval(
                "SELECT count(*) FROM worker_heartbeats WHERE worker_name='integration-test'"
            ) == 1
            assert await db.get_rate_limit() == 20
            await db.set_rate_limit(2, owner_id)
            assert await db.get_rate_limit() == 2
            fingerprint = "a" * 64
            assert await db.check_rate(fingerprint, 20) is True
            assert await db.check_rate(fingerprint, 20) is True
            assert await db.check_rate(fingerprint, 20) is False
            await db.set_maintenance_mode(True, owner_id)
            assert await db.maintenance_mode() is True
            await db.set_maintenance_mode(False, owner_id)
            assert await db.maintenance_mode() is False

            await db.save_route(owner_id, 9900, "encrypted-user-route", 7, fingerprint)
            assert await db.get_route(owner_id, 9900) == "encrypted-user-route"

            export = await db.export_user_data(sender_id)
            assert export["user_id"] == sender_id
            assert export["feedback"][0]["comment"] == "Helpful response"
            assert await db.erase_user_data(sender_id, settings.encryption_key.get_secret_value()[:64].ljust(64, "0")) is True
            assert await db.user_latest_conversation(sender_id) is None
            assert await db.export_user_data(sender_id) == {"user_id": sender_id, "account": None}
        finally:
            await db.close()

    asyncio.run(scenario())
