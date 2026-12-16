# Reza Admin Dashboard

Next.js server-rendered admin UI. The browser never receives the API bearer token.

## Required environment

Copy `.env.example` to a private `.env.local` and set:

- `AUTH_SECRET`: long random secret (at least 32 random bytes).
- `AUTH_GOOGLE_ID` and `AUTH_GOOGLE_SECRET`: OAuth credentials for the dashboard origin.
- `ADMIN_EMAILS`: comma-separated verified Google accounts allowed to sign in. The owner email must also be configured as `ADMIN_EMAIL` on the API service and linked to the owner Telegram ID. Additional dashboard admins need a matching active Telegram admin account, an email assigned by the owner, and inclusion in this allowlist.
- `DASHBOARD_API_URL`: base URL of the private API origin.
- `DASHBOARD_API_TOKEN`: same secret configured on the API service.

Register the OAuth callback as `https://YOUR-DASHBOARD-DOMAIN/api/auth/callback/google`.
Do not prefix secrets with `NEXT_PUBLIC_`.

## Run locally

```bash
npm install
npm run dev
```

## Security deployment checklist

- Use HTTPS only and set the correct canonical Auth.js host configuration for the hosting platform.
- Enforce MFA for the allowlisted administrator account in the Google identity provider before enabling access. Google OAuth sign-in alone does not prove that MFA was used in a particular login.
- Keep the API token only in the dashboard server environment and the API server environment.
- Restrict the API origin to the dashboard where possible; do not expose the dashboard publicly until identity-provider MFA enforcement and production review are complete.
- Rotate OAuth credentials and API tokens if exposed.
- The UI shows aggregate metrics, user consent flags, channel settings, market quotes, moderation report metadata, and audit events. It supports user blocking/unblocking, channel enable/disable, report status updates, and blocking the sender associated with an open report. The sender ID is decrypted only inside the API and is never returned to the dashboard. It never exposes message bodies, captions, media, or encrypted sender IDs.

## Hosting status

The dashboard is not included in the free bot runtime. The bot's core features run independently through GitHub Actions; the dashboard and API can be deployed later only if a suitable no-cost hosting option is verified.

This dashboard is an initial implementation, not a production security certification.
