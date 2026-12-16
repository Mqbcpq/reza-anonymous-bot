# Reza Telegram Messaging Bot

Telegram messaging bot that forwards messages to its owner and explicitly authorized support admins with a clear sender-identity disclosure, optional channel announcements, and market-data API.

## Stack
- Python 3.12, aiogram 3, FastAPI
- Neon PostgreSQL
- GitHub Actions scheduled runner for the bot and broadcast worker

## Local setup
1. Create a Python 3.12 virtual environment.
2. Install dependencies: `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env`.
4. Set `BOT_TOKEN`, `DATABASE_URL`, `ENCRYPTION_KEY`, and `ADMIN_ID`.
5. Apply migrations `001` through `017` in order. Recommended: preview with `python -m scripts.migrate` (dry run), verify the target database and a restorable backup, then apply with `python -m scripts.migrate --apply`. The runner takes a PostgreSQL advisory lock, applies each migration transactionally, and verifies checksums. Migration `006` adds conversation/ticket and preferences; `007` adds admin roles, scheduling, feedback and operations foundations; `008` adds the anonymous poll delivery queue; `009` adds the user notification center and optional referral attribution; `010` enables complete personal-data erasure across current and legacy encrypted routes; `011` adds deduplicated reminders for unanswered tickets; `012` rechecks opt-out immediately before queued broadcast and poll delivery; `013` seeds the configurable anti-spam rate limit; `014` records attempts atomically even when Telegram delivery fails; `015` adds allowlisted metadata-only ticket automation; `016` makes automation execution idempotent under concurrent messages; `017` versions the sender disclosure and requires users to see an updated notice whenever the authorized admin roster changes.
6. Start the bot: `python -m apps.bot.main`.
7. Start the broadcast worker separately: `python -m apps.worker.broadcast`.
8. Start the API: `uvicorn apps.api.main:app --host 0.0.0.0 --port 8000`.

Generate an encryption key:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Implemented
- Sender-visible identity disclosure before first message forwarding; the bot is not anonymous. Public Telegram identity is shown to the owner and every active authorized support admin.
- Text/media delivery to the owner with sender display name, username (if present), numeric Telegram ID, and profile link.
- Encrypted short-lived reply routes so the owner can reply to the originating sender.
- `/myid`, `/send`, `/privacy`, `/block`, and `/report`.
- `/unsubscribe` remains a working compatibility command that opts the user out of future announcements; `/announcements on` re-enables them.
- Sender rate limiting using keyed pseudonymous fingerprints.
- Admin channel registration with `/addchannel -100...` and disable with `/removechannel -100...`.
- Admin-created announcements: reply to a message in the bot's private chat with `/broadcast`, then confirm with `/broadcast confirm`; all registered users who have not opted out of announcements are recipients.
- `/help` command with the user-facing command guide.
- Queue-based announcements to all registered users who have not opted out.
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

## Free hosting layout

- The repository is public, so standard GitHub-hosted `ubuntu-latest` runners are free and unlimited under GitHub's published Actions policy.
- `.github/workflows/free-bot-runtime.yml` starts the bot and broadcast worker every six hours.\n- `.github/workflows/encrypted-db-backup.yml` creates a weekly encrypted PostgreSQL backup and verifies a restore in a disposable PostgreSQL service. It requires the `BACKUP_DATABASE_URL` (direct, unpooled Neon URL) and `BACKUP_ENCRYPTION_KEY` GitHub Actions secrets; without them it fails closed. See `docs/BACKUP_AND_RESTORE.md`. Each run is capped at just under six hours and exits cleanly before the next scheduled run.
- This is a best-effort hobby setup, not guaranteed 24/7 hosting: scheduled jobs can be delayed, and there can be short gaps between runs.
- The API and Next.js dashboard remain in the repository but are not deployed in this minimal free runtime. Core bot messaging, moderation commands, and broadcast delivery run in the scheduled process.
- GitHub Actions scheduled runs are best-effort and may be delayed or dropped during platform load; scheduling away from the top of the hour reduces, but does not eliminate, this risk. See the [GitHub Actions schedule documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).
- Add these four values under GitHub repository **Settings → Secrets and variables → Actions → New repository secret**: `BOT_TOKEN`, `DATABASE_URL`, `ENCRYPTION_KEY`, and `ADMIN_ID`. Never put their values in source code or chat.
- The Neon database remains the persistent store. Before deploying this branch, verify a restorable backup and apply migrations 006–017 in order using the dry-run-first migration runner; the repository work has not applied these migrations to your production database. No paid Render services are used.



## Admin dashboard
- Next.js dashboard in `dashboard/` provides server-rendered overview metrics, support conversation queue, query/status/priority/category filters, supervisor assignment and status/priority/category controls, user blocking/unblocking, moderation report status updates, audit events, market data, and channel enable/disable controls.
- Google OAuth is restricted to the exact verified `ADMIN_EMAIL`; the API bearer token is used only on the server and is never exposed to browser code.
- Configure identity-provider MFA for the allowlisted Google account before enabling access. OAuth alone does not prove MFA was used for a given login.
- See `dashboard/README.md` for environment variables and setup. Dashboard CI runs a separate Next.js production build.

## Current limitations before production
- The dashboard supports a comma-separated Google OAuth allowlist (`ADMIN_EMAILS`, with `ADMIN_EMAIL` retained for compatibility), requires verified email, and maps the authenticated email to a Telegram admin record with server-side API role checks. Identity-provider MFA enforcement, production hosting, and a full security review remain deployment prerequisites. Admin API endpoints require both the server-held bearer token and the mapped admin identity.
- Favorites, price alerts, and chart history are not implemented yet. The moderation dashboard can now block the reported sender without exposing the encrypted sender ID to the browser.
- PostgreSQL migration and database integration tests run in CI. Telegram Bot API/media end-to-end tests, live market-provider verification, load tests, and a production security review are still required.
- Broadcast delivery is retryable and deduplicated in the database, but Telegram copy delivery is at-least-once if a process crashes after Telegram accepts a message and before the database update.
- The NerkhAra market adapter must be verified against live responses in the deployed environment.
- The API and dashboard still need deployment and private environment secrets; production behavior and uptime have not yet been verified.

Do not treat the repository as a fully production-certified system until the remaining checks and dashboard work are complete.
