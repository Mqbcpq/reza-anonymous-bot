# Reza Anonymous Bot

A privacy-first Telegram anonymous messaging bot with an opt-in channel announcement system, market-data display, and an administrative web dashboard.

## Planned stack

- Telegram bot: Python, aiogram 3
- API: FastAPI
- Web dashboard: Next.js + TypeScript
- Database: Neon PostgreSQL
- Queue/cache: Redis-compatible Valkey
- Hosting: Render

## Privacy principles

- Anonymous message content and media are not persisted in the application database or application logs.
- Sender identifiers are retained only as encrypted, short-lived reply-routing data.
- Anonymous messaging consent and announcement consent are separate, explicit opt-ins.
- Users can withdraw the relevant consent using the bot commands.
- Logs and audit events must avoid message content and unnecessary personal data.

## Core modules

- Anonymous messaging and moderation
- Consent and privacy controls
- Channel broadcast queue
- Market-data collection and normalization
- Admin API and dashboard
- Background workers and scheduled cleanup

## Deployment

Configuration and secrets must be supplied through the hosting provider's secret/environment-variable settings. Never commit bot tokens, database URLs, encryption keys, or webhook secrets.

The initial implementation and deployment configuration will be added incrementally.
