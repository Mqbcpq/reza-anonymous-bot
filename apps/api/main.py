from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from core.market import MarketProvider


market = MarketProvider()


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await market.close()


app = FastAPI(title="Reza Anonymous Bot API", version="0.2.0", lifespan=lifespan)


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
        # Never return a stale or unverified quote as live data.
        raise HTTPException(
            status_code=503,
            detail="Market data is temporarily unavailable or outside the freshness window.",
        ) from exc
