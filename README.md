# Reza Anonymous Bot

Privacy-first Telegram bot project. This repository is under active implementation and is not yet production-ready.

## Stack
- Python 3.12, aiogram 3, FastAPI
- Neon PostgreSQL
- Render worker and API web service

## Local setup
1. Create a virtual environment and install `requirements.txt`.
2. Copy `.env.example` to `.env`.
3. Set `BOT_TOKEN`, `DATABASE_URL`, `ENCRYPTION_KEY`, and `ADMIN_ID`.
4. Apply `migrations/001_privacy_first_schema.sql` to a development database.
5. Run `python -m apps.bot.main` for the bot.
6. Run `uvicorn apps.api.main:app --host 0.0.0.0 --port 8000` for the API.

Generate a Fernet encryption key:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Privacy
- Message content and media are not inserted into application tables or logged by application code.
- Sender IDs used for reply routing are encrypted and expire.
- Anonymous messaging and channel announcements use separate consent records.
- Message metadata is retained for rate limiting and audit without content.
- Never commit tokens, database URLs, or encryption keys.

## Implemented foundation
- Explicit opt-in for anonymous messaging and broadcast notices.
- /stop and /unsubscribe consent withdrawal.
- /privacy and /myid.
- Text/media copy-based anonymous delivery and reply routing with encrypted sender IDs.
- Hourly sender rate limit and expiring pending recipient selection.
- FastAPI health endpoint.
- Additive database migration.

## Not yet production-ready
Broadcast fan-out worker, live market data providers, alert scheduler, dashboard authentication/UI, abuse-reporting workflow, comprehensive tests, and production deployment verification remain to be completed. Do not announce this bot as fully operational until these are implemented and tested.
