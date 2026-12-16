# Reza Anonymous Bot — Ultimate Edition

## Delivery contract

This is an additive upgrade. Existing commands, identity disclosure, encrypted reply routes, moderation, channel registration, broadcasts, market summary, and current database records must remain available unless a separate migration explicitly deprecates them after compatibility tests.

All changes are developed on `ultimate-edition`, not directly on `main`. Each phase must pass CI before it is considered complete. Merge/deployment is a separate release step.

## Repository audit (baseline: main @ 143b8f4a861a03577a9fe3ba0a2ef706949f5dea)

### Existing foundations
- Python 3.12, aiogram 3, FastAPI, Neon PostgreSQL.
- Existing additive migrations 001–005; user registry, consent records, blocks, message event fingerprints, encrypted reply routes with TTL, moderation reports, audit events, broadcast queue and per-recipient delivery tracking.
- Bot already forwards text/media via Telegram `copy_message`; reply routing supports owner replies.
- Broadcast worker has retries and recovery for stale processing jobs.
- FastAPI admin API and Next.js/Auth.js dashboard already exist, but README says they are not deployed.
- Existing CI compiles Python, runs pytest and builds the dashboard.
- Free runtime uses scheduled GitHub Actions windows (up to 355 minutes, every six hours); this is best-effort, not 24/7 or precise scheduling.

### Gaps and risks to resolve
- Telegram RBAC and API-side dashboard RBAC are now implemented for owner, supervisor, support agent and read-only analyst. Additional dashboard identities require both a verified OAuth allowlist entry and an email linked to the Telegram admin record.
- Dashboard metrics are basic; message content is intentionally not stored, so historical reporting must begin with metadata-only analytics.
- The current bot's anonymous-message feature is not anonymous: sender identity is disclosed before forwarding. Preserve and make this disclosure even clearer; never silently expose private data.
- Broadcasts and polls target registered users who remain opted in. The worker rechecks opt-out immediately before sending, including for already queued deliveries; existing users remain opted in until they explicitly change their preference.
- Existing `/unsubscribe` handler is a compatibility stub that says the command is inactive. A real preference center must replace this safely.
- Media forwarding exists through Telegram copy semantics, but end-to-end coverage for photos, video, voice, documents, captions, and unsupported message types is missing.
- The dashboard and API are not in the free scheduled runtime. Hosting, OAuth/MFA, TLS, API network exposure, and required secrets need an explicit release checklist.
- A weekly encrypted backup workflow and disposable restore verification are implemented, but they are not active until the required GitHub Actions secrets are configured. Neon provider PITR retention and RPO/RTO still require an operator to verify the plan and project settings.
- A PostgreSQL-backed CI integration environment and migration runner now exist. A dedicated Neon staging branch and staged deployment are still not configured.

## Product scope

### Original 12 capabilities
1. Reply notifications to senders.
2. Admin dashboard and analytics.
3. Photo and video forwarding.
4. Voice-message forwarding.
5. Conversation history.
6. Saved replies.
7. Stable conversation IDs.
8. Scheduled announcements.
9. Polls and surveys.
10. Multi-admin support.
11. Conversation labels/categories.
12. Automated backups.

### Additional 20 capabilities
1. Advanced analytics dashboard.
2. Support ticket workflow.
3. Notification center.
4. Bot settings management.
5. Search and filters.
6. Health monitoring.
7. User profile and preferences.
8. Message automation.
9. Admin activity reports.
10. Localization (Persian and English first).
11. Message priority.
12. Unanswered-message reminders.
13. CSV exports.
14. Referral/deep links with attribution.
15. User feedback and satisfaction ratings.
16. Anti-spam controls.
17. Maintenance mode.
18. Media/file lifecycle management.
19. Admin error alerts.
20. Staging/test mode.

### Additional user-facing features to evaluate and implement where safe
- User language selection and accessible onboarding/help.
- User-controlled notification preferences and announcement opt-out.
- Conversation status updates and ticket receipt/estimated response guidance.
- User-initiated data export and deletion requests.
- Block/report controls and a clear safety/help route.
- Message delivery status (received, queued, delivered, failed) without exposing internal identifiers.
- Optional message edit/delete window where Telegram semantics permit it.
- Rate-limit feedback and retry guidance.
- Poll participation history and privacy-preserving results.
- Feedback after a support interaction.
- Accessibility: concise text, consistent buttons, keyboard-friendly web dashboard.
- Clear service-status and maintenance notices.

## Architecture principles

- Keep Telegram as the user interface; keep business logic in service modules shared by bot, worker and API.
- Keep PostgreSQL as the source of truth. Use additive, reversible migrations and indexes.
- Use durable queues with idempotency keys, bounded retries, dead-letter visibility and worker heartbeats.
- Use metadata-first conversation history by default. Persist message content/media only when explicitly disclosed, necessary, access-controlled, encrypted where appropriate, and subject to retention/deletion.
- Do not store Telegram file contents in GitHub or public repository artifacts. Use private object storage only if needed, with signed/short-lived access and lifecycle expiry.
- Store secrets only in deployment secret stores. Never print tokens, connection strings, OAuth secrets or encryption keys in logs or chat.
- Enforce RBAC on every API endpoint and bot command. UI hiding is not authorization.
- Log administrative action labels and actor IDs; avoid message bodies and unnecessary personal data.
- Broadcasts must have visible purpose, audience preview, confirmation, per-user preference controls, rate limits and delivery reports.
- Treat scheduled GitHub Actions as best-effort. Precise reminders and reliable schedules require an always-on worker/managed scheduler; do not promise 24/7 on free Actions.
- Feature flags and staging environment must protect existing users during rollout.

## Phased implementation plan

### Phase 0 — Baseline and release safety
- Pin current main SHA and preserve it as rollback point.
- Create a dedicated branch and add this plan.
- Capture baseline CI, bot command list, API routes, schema and workflow status.
- Add staging config and deployment/runbook docs; verify migration runner strategy. **Implemented:** transactional/checksummed migration runner (dry-run by default), isolated PostgreSQL CI service and backup/restore runbook. Neon staging branch and production release config remain.
- Add regression tests for existing commands, privacy disclosure, replies, blocking/reporting and broadcast queue.
**Exit criteria:** baseline and PostgreSQL migration/integration tests pass; no existing feature removed; production rollback rehearsal remains.

### Phase 1 — Data model and conversation core
- Add stable conversation/ticket IDs, conversation status, category, priority, assignment and timestamps.
- Add notification outbox, saved replies, user preferences and localized strings.
- Add metadata-only history and retention/deletion jobs.
- Preserve encrypted short-lived reply routing and existing message_events.
**Exit criteria:** migrations run on a disposable DB; existing records remain; idempotency and retention tests pass.

### Phase 2 — User experience and messaging
- Reply notifications, delivery status, ticket receipt/status, saved replies.
- Test photos, videos, voice, audio, documents, captions, albums and unsupported types.
- User profile/preferences, language selection, announcement preferences, feedback, polls, deep links.
- Clear privacy notice and user-facing data export/deletion.
**Exit criteria:** Telegram integration tests cover supported message types and all user actions have clear responses.

### Phase 3 — Admin workflow
- RBAC multi-admin roles (owner, supervisor, support agent, read-only analyst).
- Assignment, labels, priority, saved replies, search/filter, ticket lifecycle and reminders.
- Admin audit reports and notification center.
**Exit criteria:** authorization tests prove least privilege for every route/command; actions are audited.

### Phase 4 — Dashboard and analytics
- Advanced aggregates and time-series charts without collecting message bodies.
- Ticket/conversation list, search, filters, user profile/preferences, admin activity, CSV export.
- Bot settings, maintenance mode, automation rule management, staging/test mode.
- Persian/English interface and accessible responsive design.
**Exit criteria:** dashboard build, lint, API contract tests, OAuth/MFA and server-only secret checks pass.

### Phase 5 — Scheduling, automation and reliability
- Scheduled announcements/polls/reminders with preview, audience preferences, cancellation and delivery reports.
- Durable automation rules with allowlisted triggers/actions, audit logs and loop prevention.
- Health/readiness endpoints, worker heartbeat, queue lag, error alerts, anti-spam configuration.
- Replace best-effort scheduling for time-critical tasks with a reliable scheduler/worker if hosting is approved.
**Exit criteria:** retries, duplicate prevention, failure recovery and time-zone tests pass.

### Phase 6 — Files, backups and recovery
- Optional private object storage for media only when necessary; encryption, signed URLs and automatic expiry.
- Encrypted automated database backups, retention rotation, restore drills and documented RPO/RTO.
- Export/deletion workflows include backup retention policy and legal/privacy review.
**Exit criteria:** successful restore into isolated staging and verified data integrity.

### Phase 7 — Release and rollout
- Full regression/security/privacy tests, dependency review and migration rehearsal.
- Deploy dashboard/API/worker with secrets in hosting environment, HTTPS, MFA and network restrictions.
- Canary rollout, monitor errors/queue lag, rollback plan and user-facing release notes.
**Exit criteria:** production smoke tests pass and all critical services are healthy.

## Required test matrix

- Python compile, unit tests, async DB integration tests, migration forward/rollback checks.
- Telegram handler tests: /start, /help, /privacy, /myid, /send, /block, /report, reply flow, broadcast confirmation, channel management, maintenance mode.
- Media: photo, video, voice, audio, document, animation, album, caption, file-too-large/unsupported.
- Privacy: identity disclosure before first forward; no message body in DB/logs by default; TTL expiry; export/delete; consent and announcement preferences.
- Security: RBAC matrix, OAuth allowlist, MFA deployment checks, CSRF/session checks, rate limits, injection/CSV formula safety, secret scanning.
- Reliability: duplicate update handling, queue recovery, worker restart, Telegram API failures, database disconnect, backup restore.
- Dashboard: lint, TypeScript, production build, API contract and responsive/accessibility checks.

## User-facing promise

The bot is not anonymous: it discloses the sender's public Telegram identity to the owner before forwarding. Keep that disclosure accurate in every language and onboarding path. Never add covert tracking, hidden identity disclosure, or undisclosed content retention.

## Status (updated 2026-12-16)

### Implemented in `ultimate-edition`
- [x] Additive migrations 006–017 and transactional/checksummed migration runner; CI applies the complete schema to a disposable PostgreSQL service.
- [x] Conversation/ticket metadata, assignment, priority/category, reply routing, saved replies, feedback, polls, referrals, notifications and data export/erasure paths.
- [x] Admin roles and API-side role checks, OAuth email allowlist mapping, conversation filters and CSV export.
- [x] Scheduled announcements, poll delivery queue, opt-out recheck at send time, unanswered-ticket reminders and bounded rate limiting.
- [x] Allowlisted metadata-only automation with transactional idempotency.
- [x] Encrypted backup workflow with disposable restore verification logic; activation still requires repository secrets.
- [x] CI and Dashboard CI pass on commit `05081658`; unsubscribe compatibility fix is committed after that verification and its new CI run is pending.

### Remaining before production
- [ ] Verify the latest CI run after the unsubscribe compatibility change.
- [ ] Add Telegram Bot API integration tests for supported message types, albums, failure/retry behavior and admin reply routing.
- [ ] Complete end-to-end English localization; current language selection is partial and some responses remain Persian.
- [ ] Complete staging with a separate database branch and test bot token; no staging or production deployment has been performed.
- [ ] Configure backup secrets in GitHub repository settings and run a real encrypted backup/restore rehearsal. Do not put secrets in source control or chat.
- [ ] Verify Neon production backup/PITR retention, restore point and operational RPO/RTO.
- [ ] Deploy API/dashboard/worker with HTTPS, verified OAuth/MFA, restricted network access and production smoke tests.
- [ ] Run load, dependency, security and privacy reviews; perform rollback rehearsal.
- [ ] Release from the draft PR only after the above checks and explicit release approval.

The free GitHub Actions runtime is best-effort and only runs from the configured `main` branch schedule. It is not a 24/7 service. The draft PR has not been merged, and no production database migration or deployment has been performed.
