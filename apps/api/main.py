import hmac
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.config import Settings
from core.db import Database
from core.market import MarketProvider

settings = Settings()
db = Database(settings)
market = MarketProvider()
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
    return {"status": "ok"}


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
