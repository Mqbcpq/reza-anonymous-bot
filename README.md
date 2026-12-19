# Reza Telegram Messaging Bot

Telegram messaging bot that forwards messages to its owner with a clear sender-identity disclosure, optional channel announcements, and market-data API.

## Stack
- Python 3.12, aiogram 3, FastAPI
- Neon PostgreSQL
- GitHub Actions scheduled runner for the bot and broadcast worker

## Local setup
1. Create a Python 3.12 virtual environment.
2. Install dependencies: `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env`.
4. Set `BOT_TOKEN`, `DATABASE_URL`, `ENCRYPTION_KEY`, and `ADMIN_ID`.
5. Apply migrations `001` through `006` in order (migration `006` adds AI runtime and per-chat manual pause state).
6. Start the bot: `python -m apps.bot.main`.
7. Start the broadcast worker separately: `python -m apps.worker.broadcast`.
8. Start the API: `uvicorn apps.api.main:app --host 0.0.0.0 --port 8000`.

Generate an encryption key:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Implemented
- Sender-visible identity disclosure before first message forwarding; the bot is not anonymous.
- Text/media delivery to the owner with sender display name, username (if present), numeric Telegram ID, and profile link.
- Encrypted short-lived reply routes so the owner can reply to the originating sender.
- `/myid`, `/privacy`, `/block`, and `/report`.
- AI replies are enabled by default when an AI provider key is configured. Text replies use NVIDIA; image understanding, editing, and generation use Gemini first when `GEMINI_API_KEY` is configured, with NVIDIA image/vision fallback. The owner can inspect `/ai_status`; `/ai_on` reports the default-on state. An owner reply pauses AI for that sender, and `/ai_resume` (as a reply to that sender's message) resumes it. `/ai_off` does not disable AI globally.
- Message-event records use keyed pseudonymous fingerprints.
- Admin channel registration with `/addchannel -100...` and disable with `/removechannel -100...`.
- Admin-created announcements: reply to a message in the bot's private chat with `/broadcast`, then confirm with `/broadcast confirm`; all registered users are recipients.
- `/help` command with the user-facing command guide.
- Queue-based announcements to all registered users.
- Broadcast retry tracking and automatic expiry cleanup.
- Market summary API at `GET /market/summary` and bot command `/price`.
- Source timestamp checks; stale or invalid market data returns unavailable rather than being presented as live.
- Additive Neon schema migrations; the existing legacy tables are retained.
- GitHub Actions syntax compilation and privacy unit tests.

## Privacy model
- The bot is not anonymous: senders are told before forwarding that the owner receives their public Telegram profile fields.
- The owner receives sender display name, username when available, numeric Telegram ID, and a profile link alongside each forwarded message.
- Phone number and email are not automatically provided by Telegram's Bot API.
- Message text, captions, and media are not stored in application tables or application logs.
- AI replies are enabled by default when an AI provider key is configured. Text messages are sent to NVIDIA. Photos sent for analysis, editing, or generation are sent to Google Gemini first when `GEMINI_API_KEY` is configured; if Gemini is unavailable, the photo may be sent to the configured NVIDIA vision/image fallback. Sender names and Telegram IDs are not included in model requests. Recently received photos may be held in process memory for up to 15 minutes for a follow-up edit; this cache is lost when the runtime restarts. The bot discloses external AI processing to users before their messages are forwarded. Providers may process submitted content under their own terms.
- Reply routing stores encrypted sender IDs with a configurable expiry.
- Rate-limit event records use keyed fingerprints rather than raw sender IDs.
- Broadcast records store only message/channel identifiers and delivery status.
- Audit events store action labels, not message content.

## Environment variables
- `BOT_TOKEN`
- `DATABASE_URL` (use Neon pooled connection URL for long-running app services)
- `ENCRYPTION_KEY` (Fernet key; keep private)
- `ADMIN_ID` (numeric Telegram user ID)
- `AI_API_KEY` (NVIDIA API key for text replies and image fallback; never commit or share it)
- `GEMINI_API_KEY` (optional Gemini API key; image understanding, editing, and generation use Gemini first when configured)
- `GEMINI_VISION_MODEL` (optional; defaults to `gemini-3.8-flash`)
- `GEMINI_IMAGE_MODEL` (optional; defaults to `gemini-3.1-flash-image`)
- `AI_MODEL` (optional; defaults to `nvidia/nemotron-3-ultra-550b-a55b`)
- `AI_API_BASE_URL` (optional; defaults to `https://integrate.api.nvidia.com/v1`)
- `IMAGE_API_URL` (optional; defaults to the NVIDIA FLUX.2 Klein image endpoint)
- `IMAGE_API_KEY` (optional separate image API key; falls back to `AI_API_KEY`)
- `REPLY_ROUTE_TTL_DAYS` (optional; defaults to 7)

Never commit secrets or send them in chat.

## Free hosting layout

- The repository is public, so standard GitHub-hosted `ubuntu-latest` runners are free and unlimited under GitHub's published Actions policy.
- `.github/workflows/free-bot-runtime.yml` starts the bot and broadcast worker every six hours. Each run is capped at just under six hours and exits cleanly before the next scheduled run.
- This is a best-effort hobby setup, not guaranteed 24/7 hosting: scheduled jobs can be delayed, and there can be short gaps between runs.
- The API and Next.js dashboard remain in the repository but are not deployed in this minimal free runtime. Core bot messaging, moderation commands, and broadcast delivery run in the scheduled process.
- GitHub Actions scheduled runs are best-effort and may be delayed or dropped during platform load; scheduling away from the top of the hour reduces, but does not eliminate, this risk. See the [GitHub Actions schedule documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).
- Add these required values under GitHub repository **Settings → Secrets and variables → Actions → New repository secret**: `BOT_TOKEN`, `DATABASE_URL`, `ENCRYPTION_KEY`, `ADMIN_ID`, and `AI_API_KEY`. Add `GEMINI_API_KEY` to enable Gemini-first image analysis, editing, and generation. Optionally add `IMAGE_API_KEY` for a separate NVIDIA image fallback key. Never put secret values in source code or chat.
- The Neon database remains the persistent store; migrations 001–005 were previously applied; apply migration 006 before enabling AI. No paid Render services are used.



## Admin dashboard
- Next.js dashboard in `dashboard/` provides server-rendered overview metrics, user blocking/unblocking, moderation report status updates, audit events, market data, and channel enable/disable controls.
- Google OAuth is restricted to the exact verified `ADMIN_EMAIL`; the API bearer token is used only on the server and is never exposed to browser code.
- Configure identity-provider MFA for the allowlisted Google account before enabling access. OAuth alone does not prove MFA was used for a given login.
- See `dashboard/README.md` for environment variables and setup. Dashboard CI runs a separate Next.js production build.

## Current limitations before production
- The dashboard and Google OAuth allowlist are implemented, but identity-provider MFA enforcement, production hosting, and a full security review remain deployment prerequisites. Admin API endpoints are bearer-token protected.
- Favorites, price alerts, and chart history are not implemented yet. The moderation dashboard can now block the reported sender without exposing the encrypted sender ID to the browser.
- Telegram/market provider end-to-end tests, database integration tests, and load tests are still required.
- Broadcast delivery is retryable and deduplicated in the database, but Telegram copy delivery is at-least-once if a process crashes after Telegram accepts a message and before the database update.
- The NerkhAra market adapter must be verified against live responses in the deployed environment.
- The API and dashboard still need deployment and private environment secrets; production behavior and uptime have not yet been verified.

Do not treat the repository as a fully production-certified system until the remaining checks and dashboard work are complete.
