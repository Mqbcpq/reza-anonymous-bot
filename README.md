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
- Text AI can use NVIDIA or NoTrack according to `AI_PROVIDER`; image understanding, editing, generation, and audio transcription use Google Gemini. AI is controlled globally by the owner with `/ai_on` and `/ai_off`. Senders see an external-processing notice and can acknowledge it once with a button in `/start`; there are no user-facing AI enable/disable commands. An owner reply pauses AI for that sender, and `/ai_resume` resumes it.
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

## Group features
- Add the bot to a Telegram group, grant administrator rights (delete messages and restrict members), then run `/group_setup` as a group administrator.
- `/group_panel` configures AI mention/reply, welcome/leave notices, duplicate/flood guards, link checks, and profanity filtering per group. Destructive automatic filters are off by default.
- AI replies only when mentioned or when a member replies to the bot. Group image analysis uses the configured NVIDIA vision endpoint and requires `NVIDIA_API_KEY`; the text AI master switch `/ai_on` must also be enabled by the bot owner.
- Moderation commands: `/warn`, `/mute`, `/unmute`, `/ban`, `/unban <user_id>`, and `/warnings` (admin-only).
- Group tools: `/poll question | option 1 | option 2`, `/suggest text`, `/leaderboard`, and `/group_stats`.
- `/checklink URL` performs basic URL risk heuristics. Confirmed URLhaus matching requires an optional `URLHAUS_AUTH_KEY` repository secret. Heuristic results are not proof that a URL is malicious or safe.
- Enable daily aggregate reports per group with `/group_daily_on`; disable with `/group_daily_off`. GitHub Actions sends enabled reports at 20:00 UTC. Delivery is best-effort because scheduled Actions are not guaranteed.
- The admin dashboard includes a multi-group metrics table. The dashboard/API must be separately deployed and configured to be reachable.
- Group message bodies are not persisted by these features; only aggregate event counts, group settings, warning records, and activity points are stored.

## Privacy model
- The bot is not anonymous: senders are told before forwarding that the owner receives their public Telegram profile fields.
- The owner receives sender display name, username when available, numeric Telegram ID, and a profile link alongside each forwarded message.
- Phone number and email are not automatically provided by Telegram's Bot API.
- Message text, captions, and media are not stored in application tables or application logs.
- AI processing is off until the owner enables it. Text messages and text used for writing tools are sent to the configured NVIDIA or NoTrack chat API only after the sender acknowledges the external-processing notice once in `/start`. Photos and short audio clips may be sent to Google Gemini when the owner has enabled AI and the sender has acknowledged the notice. Sender names and Telegram IDs are not included in model requests. Recently received photos may be held in process memory for up to 15 minutes for a follow-up edit; this cache is lost when the runtime restarts. Providers may process submitted content under their own terms. A sender can contact the owner to request that AI processing stop or to request deletion.
- Reply routing stores encrypted sender IDs with a configurable expiry.
- Rate-limit event records use keyed fingerprints rather than raw sender IDs.
- Broadcast records store only message/channel identifiers and delivery status.
- Audit events store action labels, not message content.

## Environment variables
- `BOT_TOKEN`
- `DATABASE_URL` (use Neon pooled connection URL for long-running app services)
- `ENCRYPTION_KEY` (Fernet key; keep private)
- `ADMIN_ID` (numeric Telegram user ID)
- `NVIDIA_API_KEY` (optional; preferred for text chat when `AI_PROVIDER=auto`)\n- `AI_PROVIDER` (`auto`, `nvidia`, or `notrack`; default `auto`)\n- `NVIDIA_MODEL` (default `nvidia/llama-3.1-nemotron-ultra-253b-v1`; set this to a model available to your NVIDIA account)\n- `NOTRACK_API_KEY` (fallback provider when NVIDIA is not configured, or use `AI_PROVIDER=notrack`)
- `GEMINI_API_KEY` (optional; required only for the existing private-chat image/audio features)
- `URLHAUS_AUTH_KEY` (optional; enables URLhaus reputation lookups for group links)
- `GEMINI_VISION_MODEL` (optional; defaults to `gemini-3.8-flash`)
- `GEMINI_IMAGE_MODEL` (optional; defaults to `gemini-3.1-flash-image`)
- `REPLY_ROUTE_TTL_DAYS` (optional; defaults to 7)

Never commit secrets or send them in chat.

## Free hosting layout

- The repository is public, so standard GitHub-hosted `ubuntu-latest` runners are free and unlimited under GitHub's published Actions policy.
- `.github/workflows/free-bot-runtime.yml` starts the bot and broadcast worker every six hours. Each run is capped at just under six hours and exits cleanly before the next scheduled run.
- This is a best-effort hobby setup, not guaranteed 24/7 hosting: scheduled jobs can be delayed, and there can be short gaps between runs.
- The API and Next.js dashboard remain in the repository but are not deployed in this minimal free runtime. Core bot messaging, moderation commands, and broadcast delivery run in the scheduled process.
- GitHub Actions scheduled runs are best-effort and may be delayed or dropped during platform load; scheduling away from the top of the hour reduces, but does not eliminate, this risk. See the [GitHub Actions schedule documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).
- Add these required values under GitHub repository **Settings → Secrets and variables → Actions → New repository secret**: `BOT_TOKEN`, `DATABASE_URL`, `ENCRYPTION_KEY`, `ADMIN_ID`, and `NOTRACK_API_KEY`. Add `GEMINI_API_KEY` only if image features should remain enabled. Text chat uses NVIDIA when `NVIDIA_API_KEY` is configured in `auto` mode, otherwise NoTrack; image features use Gemini. The bot does not silently fail over to a second text provider. Never put secret values in source code or chat.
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
