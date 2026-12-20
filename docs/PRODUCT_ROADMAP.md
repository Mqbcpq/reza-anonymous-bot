# Product Roadmap — Reza Messaging Platform

## Product direction
Evolve the Telegram bot into a modular, privacy-first communication platform. Existing behavior must remain stable while features are introduced behind feature flags and tested incrementally.

## Non-negotiable privacy and safety rules
- Be transparent: this bot is not anonymous if the owner can see sender identity. Clearly disclose exactly what the recipient can see before a message is sent.
- Never expose a sender's identity to another user through AI, analytics, exports, logs, or moderation UI.
- Do not send message content to an external AI provider unless the user has been clearly informed and the feature is enabled. Prefer opt-in processing, data minimization, and short retention.
- Do not store raw message bodies for analytics. Store aggregate counts and minimal event metadata.
- Provide block, report, pause, delete, and data-export controls where appropriate.
- AI may suggest respectful replies and de-escalation. It must not generate targeted harassment, threats, identity guessing, or abusive retaliation.
- Apply rate limits, abuse reporting, human review for serious moderation decisions, and an appeal path.

## Existing platform baseline to audit
The current README describes aiogram 3, FastAPI, Neon PostgreSQL, AI text processing via NoTrack, image features via Gemini, a dashboard, moderation commands, and a GitHub Actions scheduled runtime. Before implementation, verify actual source and migrations; documentation may be stale. Do not assume Render or 24/7 hosting is active.

## AI experience — expanded feature set

### Writing and reply studio
- Multi-style reply suggestions: friendly, concise, formal, humorous, calm, supportive, and firm-but-respectful.
- Rewrite, shorten, expand, clarify, correct spelling, and adjust formality.
- Generate several candidate replies with a short explanation of tone.
- Smart quick replies based on message intent (question, thanks, invitation, feedback, apology, request).
- Context-aware suggestions using only the current conversation context the user has consented to share.
- User-defined phrasebook and saved reply templates.
- Draft preview and explicit user approval before sending; never auto-send AI-generated replies by default.

### Understanding and organization
- Intent classification and topic labels.
- Automatic language detection and tone-preserving translation.
- Long-message summaries and action-item extraction.
- Detect likely duplicate messages and repeated spam.
- Search and filters by date, category, unread/read, starred, and user-created labels.
- Optional daily digest with aggregate counts and topic summaries; no sender identity in the digest.

### Accessibility and multimodal
- Opt-in voice transcription and text-to-speech for bot-generated content.
- Image description only after clear disclosure and user opt-in.
- OCR for user-submitted images where supported, with sensitive text warning and deletion controls.
- Plain-language explanations and adjustable reading complexity.
- Language-learning mode for translations and writing corrections.

### Personalization with user control
- Per-user language, reply tone, notification quiet hours, and AI feature toggles.
- Preference memory stored only with explicit user control and a clear reset button.
- Do not infer sensitive traits or build hidden psychological profiles.
- Explain why a suggestion was made and allow users to disable personalization.

### Trust and safety intelligence
- Spam, scam-link, impersonation, and harassment risk signals.
- Rate-limit and repeated-contact detection.
- Safer-reply suggestions that de-escalate conflict.
- Report queues with reason codes, moderator notes, and appeal status.
- Confidence thresholds: uncertain classifications should be flagged for review, not trigger irreversible punishment.
- Never use AI to identify anonymous senders or infer real-world identity.

## Social and inbox features
- Multiple purpose-specific inbox links with clear disclosure of what recipient can see.
- Pause inbox, quiet hours, and per-link availability windows.
- Message categories, favorites, archive, bulk delete, and notification controls.
- Anonymous polls and daily prompts with moderation.
- Reactions that do not reveal sender identity.
- Scheduled messages and reminders, with confirmation and cancel controls.
- Public confession wall only if heavily moderated, opt-in, and designed to prevent doxxing and targeted abuse.
- Simple games and conversation starters that do not require collecting personal data.
- Profile aliases and themes; avoid public popularity scores or features that encourage harassment.

## Admin, operations, analytics, and backup
- Role-based admin permissions and least privilege.
- Append-only audit trail for admin actions, without message bodies or unnecessary personal data.
- Moderation queue, user appeals, and abuse trend monitoring.
- Feature flags and staged rollout to a small test cohort.
- Health checks, structured redacted logs, alerting, and maintenance mode.
- Aggregate analytics: daily active users, message volume, delivery success, reports, blocks, and latency.
- Encrypted backups, retention policy, restore drills, and backup integrity checks.
- Data export and deletion workflows.
- Operational rollback plan and migration verification.

## Architecture principles
- Keep handlers thin; put business logic in services.
- Separate AI provider adapters, moderation, analytics, notifications, inbox, and backup modules.
- Use typed request/response models and explicit provider timeouts/retries.
- Use a job queue for slow work; never block Telegram updates on AI or media processing.
- Add idempotency keys for message delivery and scheduled jobs.
- Keep secrets in environment/secret storage, never in source control.
- Use additive database migrations and feature flags for gradual rollout.

## Delivery sequence
1. **Audit and stabilize:** inspect actual source, dependencies, commands, schema, CI, and runtime; fix documentation drift; add baseline tests.
2. **Foundation:** central feature flags, user settings, privacy controls, audit events, and consistent error handling.
3. **AI v1:** opt-in reply studio, rewrite/correct/translate/summarize, intent labels, provider abstraction, quotas, and tests.
4. **Inbox UX:** categories, favorites, search, quiet hours, pause, and multiple inbox links.
5. **Moderation:** report queue, rate limits, scam/spam signals, appeals, and admin roles.
6. **Analytics and backup:** aggregate metrics, encrypted backups, restore validation, and deletion/export.
7. **Social features:** polls, daily prompts, reactions, scheduled messages, and carefully moderated community features.
8. **Production readiness:** security review, database integration tests, load tests, deployment verification, monitoring, and rollback rehearsal.

## Definition of done for each feature
- Unit and integration tests.
- Migration tested on a temporary branch before production application.
- Privacy impact reviewed and user-facing disclosure written.
- Feature flag and rollback path where applicable.
- No secrets or raw message bodies in logs.
- Documentation and setup instructions updated.
