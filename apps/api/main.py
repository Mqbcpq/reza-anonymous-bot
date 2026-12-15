from fastapi import FastAPI, Response
from core.config import Settings

app = FastAPI(title="Reza Anonymous Bot API", version="0.1.0")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
async def root() -> dict[str, str]:
    return {"service": "reza-anonymous-bot-api", "status": "running"}
