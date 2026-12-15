# Reza Anonymous Bot

Privacy-first Telegram anonymous messaging, optional channel announcements, and market-data API.

## Stack
- Python 3.12, aiogram 3, FastAPI
- Neon PostgreSQL
- One Render Free web service running the bot and broadcast worker together

## Local setup
1. Create a Python 3.12 virtual environment.
2. Install dependencies: `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env`.
4. Set `BOT_TOKEN`, `DATABASE_URL`, `ENCRYPTION_KEY`, and `ADMIN_ID`.
5. Apply migrations `001` through `005` in order (the current dashboard endpoints use the existing schema).
6. Start the bot: `python -m apps.bot.main`.
7. Start the broadcast worker separately: `python -m apps.worker.broadcast`.
8. Start the API: `uvicorn apps.api.main:app --host 0.0.0.0 --port 8000`.

Generate an encryption key:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Implemented
- Independent consent records for anonymous messaging and broadcast notices.
- `/stop` and `/unsubscribe` consent withdrawal.
- Anonymous text/media delivery by Telegram copy, with encrypted short-lived reply routes.
- `/myid`, `/send`, `/privacy`, `/block`, and `/report`.
- Sender rate limiting using keyed pseudonymous fingerprints.
- Admin channel registration with `/addchannel -100...` and disable with `/removechannel -100...`.
- Queue-based channel post fan-out to users who explicitly opted into announcements.
- Broadcast retry tracking, consent re-check before delivery, and automatic expiry cleanup.
- Market summary API at `GET /market/summary` and bot command `/price`.
- Source timestamp checks; stale or invalid market data returns unavailable rather than being presented as live.
- Additive Neon schema migrations; the existing legacy tables are retained.
- GitHub Actions syntax compilation and privacy unit tests.

## Privacy model
- Message text, captions, and media are not stored in application tables or application logs.
- Reply routing stores encrypted sender IDs with a configurable expiry.
- Rate-limit event records use keyed fingerprints rather than raw sender IDs.
- Broadcast records store only message/channel identifiers and delivery status.
- Audit events store action labels, not message content.

## Environment variables
- `BOT_TOKEN`
- `DATABASE_URL` (use Neon pooled connection URL for long-running app services)
- `ENCRYPTION_KEY` (Fernet key; keep private)
- `ADMIN_ID` (numeric Telegram user ID)
- `RATE_LIMIT_PER_HOUR` (optional; defaults to 20)
- `REPLY_ROUTE_TTL_DAYS` (optional; defaults to 7)

Never commit secrets or send them in chat.

## Free hosting layout\n\n- `render.yaml` defines exactly one `plan: free` web service; no paid workers, paid API, or paid dashboard services are created.\n- `apps.service.main` runs the Telegram polling bot, broadcast worker, and a minimal HTTP health listener in the same process.\n- Render Free services can sleep after 15 minutes without inbound traffic and may restart. The GitHub Actions workflow `free-service-keepalive.yml` pings the health endpoint every 10 minutes when the repository secret `RENDER_HEALTH_URL` is configured. This is best-effort, not an uptime guarantee.\n- Render provides 750 free instance hours per workspace each calendar month. One continuously warm service uses almost all of that allowance; do not add another always-on Render service.\n- The API and Next.js dashboard remain in the repository but are not deployed in this free layout. The bot's core messaging and broadcast functions run without them.\n- Set `RENDER_HEALTH_URL` to `https://YOUR-SERVICE.onrender.com/health` in GitHub Actions repository secrets after the free service is created.\n\n## Admin dashboard
- Next.js dashboard in `dashboard/` provides server-rendered overview metrics, user blocking/unblocking, moderation report status updates, audit events, market data, and channel enable/disable controls.
- Google OAuth is restricted to the exact verified `ADMIN_EMAIL`; the API bearer token is used only on the server and is never exposed to browser code.
- Configure identity-provider MFA for the allowlisted Google account before enabling access. OAuth alone does not prove MFA was used for a given login.
- See `dashboard/README.md` for environment variables and setup. Dashboard CI runs a separate Next.js production build.

## Current limitations before production
- The dashboard and Google OAuth allowlist are implemented, but identity-provider MFA enforcement, production hosting, and a full security review remain deployment prerequisites. Admin API endpoints are bearer-token protected.
- Favorites, price alerts, chart history, and advanced moderation review UI are not implemented yet.
- Telegram/market provider end-to-end tests, database integration tests, and load tests are still required.
- Broadcast delivery is retryable and deduplicated in the database, but Telegram copy delivery is at-least-once if a process crashes after Telegram accepts a message and before the database update.
- The NerkhAra market adapter must be verified against live responses in the deployed environment.
- The free Render service still needs its first deployment and environment secrets; production behavior and uptime have not yet been verified.

Do not treat the repository as a fully production-certified system until the remaining checks and dashboard work are complete.
