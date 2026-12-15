# Reza Admin Dashboard

Next.js server-rendered admin UI. The browser never receives the API bearer token.

## Required environment

Copy `.env.example` to a private `.env.local` and set:

- `AUTH_SECRET`: long random secret (at least 32 random bytes).
- `AUTH_GOOGLE_ID` and `AUTH_GOOGLE_SECRET`: OAuth credentials for the dashboard origin.
- `ADMIN_EMAIL`: the one verified Google account allowed to sign in.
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
- The UI shows aggregate metrics, user consent flags, channel settings, market quotes, moderation report metadata, and audit events. It supports user blocking/unblocking, channel enable/disable, and report status updates. It never exposes message bodies, captions, media, or encrypted sender IDs.

## Render deployment\n\nThe repository root `render.yaml` includes a Starter Node web service for this dashboard. Set all six dashboard environment variables in Render after creating the service, and set `DASHBOARD_API_URL` to the API service's HTTPS origin. Set the same `DASHBOARD_API_TOKEN` on the API and dashboard services. Register the Google OAuth callback using the dashboard's final HTTPS hostname.\n\nDo not apply the Blueprint until you have reviewed the cost of all four Starter services. No services are created by committing this file.\n\nThis dashboard is an initial implementation, not a production security certification.
