import hmac
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from pydantic import BaseModel

from fastapi import Depends, FastAPI, HTTPException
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
        yield
    finally:
        await market.close()
        await db.close()


app = FastAPI(title="Reza Anonymous Bot API", version="0.3.0", lifespan=lifespan)


async def require_dashboard_admin(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    expected = settings.dashboard_api_token
    if expected is None or not expected.get_secret_value():
        raise HTTPException(status_code=503, detail="Dashboard API authentication is not configured")
    supplied = credentials.credentials if credentials else ""
    if not hmac.compare_digest(supplied, expected.get_secret_value()):
        raise HTTPException(status_code=401, detail="Unauthorized")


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


@app.get("/admin/groups", dependencies=[Depends(require_dashboard_admin)])
async def admin_groups() -> dict:
    try:
        rows = await db.require_pool().fetch(
            """SELECT g.chat_id, g.title, g.message_count, g.created_at, g.updated_at,
               COALESCE((g.feature_flags->>'daily_report')::boolean,false) AS daily_report,
               COALESCE(sum(e.event_count) FILTER (WHERE e.event_type='ai_reply'),0) AS ai_replies,
               COALESCE(sum(e.event_count) FILTER (WHERE e.event_type='warning'),0) AS warnings
               FROM bot_groups g LEFT JOIN bot_group_events e ON e.chat_id=g.chat_id
               GROUP BY g.chat_id ORDER BY g.updated_at DESC LIMIT 100"""
        )
        return {"items": [dict(row) for row in rows]}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Group dashboard data is unavailable") from exc


@app.get("/admin/channels", dependencies=[Depends(require_dashboard_admin)])
async def admin_channels() -> dict:
    try:
        return {"items": await db.dashboard_channels()}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Channel settings are unavailable") from exc


class ChannelStatusUpdate(BaseModel):
    enabled: bool


@app.post("/admin/channels/{channel_id}/status", dependencies=[Depends(require_dashboard_admin)])
async def update_channel_status(channel_id: int, payload: ChannelStatusUpdate) -> dict:
    if channel_id == 0:
        raise HTTPException(status_code=422, detail="Invalid channel id")
    try:
        if payload.enabled:
            await db.register_channel(channel_id, True)
        else:
            await db.remove_channel(channel_id)
        await db.add_audit(settings.admin_id, "broadcast_channel_enabled" if payload.enabled else "broadcast_channel_disabled")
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


@app.post("/admin/users/{user_id}/block", dependencies=[Depends(require_dashboard_admin)])
async def block_admin_user(user_id: int) -> dict:
    if user_id < 1:
        raise HTTPException(status_code=422, detail="Invalid user id")
    if user_id == settings.admin_id:
        raise HTTPException(status_code=409, detail="The configured admin account cannot be blocked here")
    try:
        await db.block_user(user_id, "admin_moderation")
        await db.add_audit(settings.admin_id, "admin_user_blocked")
        return {"updated": True, "user_id": user_id, "blocked": True}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="User moderation is temporarily unavailable") from exc


@app.post("/admin/users/{user_id}/unblock", dependencies=[Depends(require_dashboard_admin)])
async def unblock_admin_user(user_id: int) -> dict:
    if user_id < 1:
        raise HTTPException(status_code=422, detail="Invalid user id")
    try:
        updated = await db.unblock_user(user_id)
        if not updated:
            raise HTTPException(status_code=404, detail="Blocked user not found")
        await db.add_audit(settings.admin_id, "admin_user_unblocked")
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


@app.post("/admin/moderation/reports/{report_id}/block-sender", dependencies=[Depends(require_dashboard_admin)])
async def block_reported_sender(report_id: int) -> dict:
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


@app.post("/admin/moderation/reports/{report_id}/status", dependencies=[Depends(require_dashboard_admin)])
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
