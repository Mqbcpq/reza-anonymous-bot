import csv
import hmac
import io
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from pydantic import BaseModel

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.config import Settings
from core.db import Database
from core.market import MarketProvider
from core.privacy import RouteCipher

settings = Settings()
db = Database(settings)
market = MarketProvider()
cipher = RouteCipher(settings)
bearer = HTTPBearer(auto_error=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    try:
        await db.ensure_owner_admin(settings.admin_id, settings.admin_email)
        yield
    finally:
        await market.close()
        await db.close()


app = FastAPI(title="Reza Anonymous Bot API", version="0.3.0", lifespan=lifespan)


async def require_dashboard_admin(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    admin_email: Annotated[str | None, Header(alias="X-Admin-Email")] = None,
) -> dict:
    expected = settings.dashboard_api_token
    if expected is None or not expected.get_secret_value():
        raise HTTPException(status_code=503, detail="Dashboard API authentication is not configured")
    supplied = credentials.credentials if credentials else ""
    if not hmac.compare_digest(supplied, expected.get_secret_value()):
        raise HTTPException(status_code=401, detail="Unauthorized")
    if not admin_email or len(admin_email) > 254 or "@" not in admin_email:
        raise HTTPException(status_code=401, detail="Dashboard identity is required")
    admin = await db.dashboard_admin_by_email(admin_email)
    if not admin:
        raise HTTPException(status_code=403, detail="Dashboard admin is not authorized")
    return admin


async def require_dashboard_support(
    admin: Annotated[dict, Depends(require_dashboard_admin)],
) -> dict:
    if admin["role"] not in {"owner", "supervisor", "support_agent"}:
        raise HTTPException(status_code=403, detail="Insufficient admin role")
    return admin


async def require_dashboard_supervisor(
    admin: Annotated[dict, Depends(require_dashboard_admin)],
) -> dict:
    if admin["role"] not in {"owner", "supervisor"}:
        raise HTTPException(status_code=403, detail="Insufficient admin role")
    return admin


async def require_dashboard_owner(
    admin: Annotated[dict, Depends(require_dashboard_admin)],
) -> dict:
    if admin["role"] != "owner":
        raise HTTPException(status_code=403, detail="Owner role required")
    return admin


@app.get("/health")
async def health() -> dict[str, str]:
    try:
        await db.require_pool().fetchval("SELECT 1")
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database is unavailable") from exc
    return {"status": "ok", "database": "ok"}


@app.get("/")
async def root() -> dict[str, str]:
    return {"service": "reza-anonymous-bot-api", "status": "running"}


@app.get("/market/summary")
async def market_summary() -> dict:
    try:
        return await market.summary()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Market data is temporarily unavailable or outside the freshness window.") from exc


@app.get("/admin/me")
async def admin_me(admin: Annotated[dict, Depends(require_dashboard_admin)]) -> dict:
    return {"email": admin["email"], "role": admin["role"], "telegram_user_id": admin["telegram_user_id"], "staging_mode": settings.staging_mode}


@app.get("/admin/overview", dependencies=[Depends(require_dashboard_admin)])
async def admin_overview() -> dict:
    try:
        return await db.dashboard_overview()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Dashboard data is temporarily unavailable") from exc


@app.get("/admin/market/summary", dependencies=[Depends(require_dashboard_admin)])
async def admin_market_summary() -> dict:
    try:
        return await market.summary()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Market data is unavailable or stale") from exc


@app.get("/admin/channels", dependencies=[Depends(require_dashboard_admin)])
async def admin_channels() -> dict:
    try:
        return {"items": await db.dashboard_channels()}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Channel settings are unavailable") from exc


class ChannelStatusUpdate(BaseModel):
    enabled: bool


@app.post("/admin/channels/{channel_id}/status")
async def update_channel_status(channel_id: int, payload: ChannelStatusUpdate, admin: Annotated[dict, Depends(require_dashboard_supervisor)]) -> dict:
    if channel_id == 0:
        raise HTTPException(status_code=422, detail="Invalid channel id")
    try:
        if payload.enabled:
            await db.register_channel(channel_id, True)
        else:
            await db.remove_channel(channel_id)
        await db.add_audit(admin["telegram_user_id"], "broadcast_channel_enabled" if payload.enabled else "broadcast_channel_disabled")
        return {"updated": True, "channel_id": channel_id, "enabled": payload.enabled}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Channel settings update failed") from exc


@app.get("/admin/users", dependencies=[Depends(require_dashboard_admin)])
async def admin_users(limit: int = 50) -> dict:
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    try:
        return {"items": await db.dashboard_users(limit)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="User data is temporarily unavailable") from exc


@app.post("/admin/users/{user_id}/block")
async def block_admin_user(user_id: int, admin: Annotated[dict, Depends(require_dashboard_support)]) -> dict:
    if user_id < 1:
        raise HTTPException(status_code=422, detail="Invalid user id")
    if await db.admin_role(user_id):
        raise HTTPException(status_code=409, detail="An admin account cannot be blocked here")
    try:
        await db.block_user(user_id, "admin_moderation")
        await db.add_audit(admin["telegram_user_id"], "admin_user_blocked")
        return {"updated": True, "user_id": user_id, "blocked": True}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="User moderation is temporarily unavailable") from exc


@app.post("/admin/users/{user_id}/unblock")
async def unblock_admin_user(user_id: int, admin: Annotated[dict, Depends(require_dashboard_support)]) -> dict:
    if user_id < 1:
        raise HTTPException(status_code=422, detail="Invalid user id")
    try:
        updated = await db.unblock_user(user_id)
        if not updated:
            raise HTTPException(status_code=404, detail="Blocked user not found")
        await db.add_audit(admin["telegram_user_id"], "admin_user_unblocked")
        return {"updated": True, "user_id": user_id, "blocked": False}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="User moderation is temporarily unavailable") from exc


@app.get("/admin/moderation/reports", dependencies=[Depends(require_dashboard_admin)])
async def moderation_reports(limit: int = 50) -> dict:
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    try:
        return {"items": await db.dashboard_reports(limit)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Moderation data is temporarily unavailable") from exc


class ConversationUpdate(BaseModel):
    status: Literal["open", "pending", "resolved", "closed"] | None = None
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    category: str | None = None


@app.post("/admin/conversations/{public_ref}/update")
async def update_admin_conversation(public_ref: str, payload: ConversationUpdate, admin: Annotated[dict, Depends(require_dashboard_support)]) -> dict:
    if not public_ref.startswith("RZ-") or len(public_ref) > 16:
        raise HTTPException(status_code=422, detail="Invalid conversation reference")
    category = payload.category.strip() if payload.category is not None else None
    if category is not None and not 1 <= len(category) <= 40:
        raise HTTPException(status_code=422, detail="category must contain 1 to 40 characters")
    if payload.status is None and payload.priority is None and category is None:
        raise HTTPException(status_code=422, detail="At least one field must be provided")
    try:
        updated = await db.update_conversation(public_ref, payload.status, payload.priority, category)
        if not updated:
            raise HTTPException(status_code=404, detail="Conversation not found")
        await db.add_audit(admin["telegram_user_id"], "conversation_updated")
        return {"updated": True, "public_ref": public_ref}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Conversation update failed") from exc


@app.get("/admin/conversations", dependencies=[Depends(require_dashboard_admin)])
async def admin_conversations(
    limit: int = 50,
    status: Literal["open", "pending", "resolved", "closed"] | None = None,
    q: str | None = None,
    priority: Literal["low", "normal", "high", "urgent"] | None = None,
    category: str | None = None,
) -> dict:
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    if q is not None and len(q) > 80:
        raise HTTPException(status_code=422, detail="q must be at most 80 characters")
    if category is not None and len(category) > 40:
        raise HTTPException(status_code=422, detail="category must be at most 40 characters")
    try:
        return {"items": await db.dashboard_conversations(limit, status, q, priority, category)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Conversation data is temporarily unavailable") from exc


class ConversationAssignment(BaseModel):
    admin_id: int


@app.post("/admin/conversations/{public_ref}/assign")
async def assign_admin_conversation(
    public_ref: str,
    payload: ConversationAssignment,
    admin: Annotated[dict, Depends(require_dashboard_supervisor)],
) -> dict:
    if not public_ref.startswith("RZ-") or len(public_ref) > 16 or payload.admin_id < 1:
        raise HTTPException(status_code=422, detail="Invalid ticket or admin id")
    try:
        assigned = await db.assign_conversation(public_ref, payload.admin_id, admin["telegram_user_id"])
        if not assigned:
            raise HTTPException(status_code=404, detail="Ticket or eligible support admin not found")
        await db.add_audit(admin["telegram_user_id"], "conversation_assigned")
        return {"assigned": True, "public_ref": public_ref, "admin_id": payload.admin_id}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Ticket assignment failed") from exc


@app.get("/admin/analytics", dependencies=[Depends(require_dashboard_admin)])
async def admin_analytics(days: int = 30) -> dict:
    if not 1 <= days <= 365:
        raise HTTPException(status_code=422, detail="days must be between 1 and 365")
    try:
        return await db.dashboard_analytics(days)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Analytics are temporarily unavailable") from exc


@app.get("/admin/automation", dependencies=[Depends(require_dashboard_admin)])
async def admin_automation_rules() -> dict:
    try:
        return {"items": await db.list_automation_rules()}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Automation rules are temporarily unavailable") from exc


@app.get("/admin/polls", dependencies=[Depends(require_dashboard_admin)])
async def admin_polls(limit: int = 50) -> dict:
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    try:
        return {"items": await db.dashboard_polls(limit)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Poll data is temporarily unavailable") from exc


@app.get("/admin/feedback", dependencies=[Depends(require_dashboard_admin)])
async def admin_feedback(limit: int = 50) -> dict:
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    try:
        return {"items": await db.dashboard_feedback(limit)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Feedback is temporarily unavailable") from exc


@app.get("/admin/scheduled-announcements", dependencies=[Depends(require_dashboard_admin)])
async def admin_scheduled_announcements(limit: int = 50) -> dict:
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    try:
        return {"items": await db.list_scheduled_announcements(limit)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Schedule data is temporarily unavailable") from exc


@app.get("/admin/health", dependencies=[Depends(require_dashboard_admin)])
async def admin_health() -> dict:
    try:
        pool = db.require_pool()
        workers = await pool.fetch(
            """SELECT worker_name,last_seen_at,
               (last_seen_at > now()-interval '15 minutes') AS healthy
               FROM worker_heartbeats ORDER BY worker_name"""
        )
        queues = await pool.fetchrow(
            """SELECT
               (SELECT count(*) FROM broadcast_jobs WHERE status='queued') AS queued_broadcasts,
               (SELECT count(*) FROM broadcast_jobs WHERE status='processing') AS processing_broadcasts,
               (SELECT count(*) FROM broadcast_jobs WHERE status='failed') AS failed_broadcasts,
               (SELECT count(*) FROM notification_outbox WHERE status='queued') AS queued_notifications"""
        )
        return {
            "workers": [{"name": r["worker_name"], "last_seen_at": r["last_seen_at"].isoformat(),
                         "healthy": bool(r["healthy"])} for r in workers],
            "queues": {key: int(queues[key]) for key in queues.keys()},
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Health data is temporarily unavailable") from exc


@app.get("/admin/conversations/export.csv", dependencies=[Depends(require_dashboard_admin)])
async def export_conversations_csv() -> StreamingResponse:
    try:
        rows = await db.dashboard_conversations(limit=10000)
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["ticket_ref", "sender_user_id", "status", "category", "priority",
                         "message_count", "created_at", "updated_at", "last_message_at"])
        for row in rows:
            values = [row["public_ref"], row["sender_user_id"], row["status"], row["category"],
                      row["priority"], row["message_count"], row["created_at"],
                      row["updated_at"], row["last_message_at"]]
            safe = []
            for value in values:
                if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
                    value = "'" + value
                safe.append(value)
            writer.writerow(safe)
        output.seek(0)
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="conversations.csv"',
                     "Cache-Control": "no-store"},
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="CSV export is temporarily unavailable") from exc


@app.get("/admin/admins", dependencies=[Depends(require_dashboard_admin)])
async def admin_accounts() -> dict:
    try:
        return {"items": await db.dashboard_admins()}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Admin roster is unavailable") from exc


class AdminEmailUpdate(BaseModel):
    email: str


@app.post("/admin/admins/{telegram_user_id}/email")
async def update_admin_email(telegram_user_id: int, payload: AdminEmailUpdate, admin: Annotated[dict, Depends(require_dashboard_owner)]) -> dict:
    email = payload.email.strip().lower()
    if telegram_user_id < 1 or len(email) > 254 or "@" not in email:
        raise HTTPException(status_code=422, detail="Invalid admin identity")
    try:
        updated = await db.set_admin_email(telegram_user_id, email)
        if not updated:
            raise HTTPException(status_code=404, detail="Active non-owner Telegram admin not found")
        await db.add_audit(admin["telegram_user_id"], "admin_dashboard_email_updated")
        return {"updated": True, "telegram_user_id": telegram_user_id}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Admin identity update failed") from exc


@app.get("/admin/audit", dependencies=[Depends(require_dashboard_admin)])
async def audit_events(limit: int = 50) -> dict:
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    try:
        return {"items": await db.dashboard_audit(limit)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Audit data is temporarily unavailable") from exc


class ReportStatusUpdate(BaseModel):
    status: Literal["reviewed", "dismissed"]


@app.post("/admin/moderation/reports/{report_id}/block-sender")
async def block_reported_sender(report_id: int, admin: Annotated[dict, Depends(require_dashboard_support)]) -> dict:
    if report_id < 1:
        raise HTTPException(status_code=422, detail="Invalid report id")
    try:
        encrypted_sender = await db.report_encrypted_sender(report_id)
        if not encrypted_sender:
            raise HTTPException(status_code=404, detail="Open report not found")
        reported_user_id = cipher.decrypt_user_id(encrypted_sender)
        if reported_user_id == settings.admin_id:
            raise HTTPException(status_code=409, detail="The configured admin account cannot be blocked")
        await db.block_user(reported_user_id, "moderation_report")
        await db.update_report_status(report_id, "reviewed")
        await db.add_audit(settings.admin_id, "moderation_report_sender_blocked")
        return {"updated": True, "report_id": report_id, "status": "reviewed", "sender_blocked": True}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Could not apply moderation action") from exc


@app.post("/admin/moderation/reports/{report_id}/status", dependencies=[Depends(require_dashboard_support)])
async def update_moderation_report(report_id: int, payload: ReportStatusUpdate) -> dict:
    if report_id < 1:
        raise HTTPException(status_code=422, detail="Invalid report id")
    try:
        updated = await db.update_report_status(report_id, payload.status)
        if not updated:
            raise HTTPException(status_code=404, detail="Open report not found")
        await db.add_audit(settings.admin_id, f"moderation_report_{payload.status}")
        return {"updated": True, "id": report_id, "status": payload.status}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Moderation update is temporarily unavailable") from exc
