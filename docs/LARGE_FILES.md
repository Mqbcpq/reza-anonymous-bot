# Large Telegram document support (up to 150 MB)

The bot can process supported document formats up to 150 MB only when it is running against the self-hosted Telegram Bot API server. Telegram's hosted Bot API limits getFile downloads to 20 MB. The private local server is configured in render.yaml and is intentionally not exposed to the public internet.

## What is included

- A private telegram-bot-api Render service built from the official TDLib server.
- A persistent 5 GB disk for the local Bot API server's working files.
- Private-network wiring from the Render bot worker to the local API server.
- Streaming downloads to temporary disk files (not a 150 MB in-memory byte buffer).
- Bounded text extraction for PDF, DOCX, TXT, MD, CSV, JSON, LOG, XML and HTML.
- A 150 MB hard limit, a DOCX expanded-size limit, and a 20,000-character extraction limit before the AI call.

## Required setup

1. Obtain your Telegram API application ID and hash from Telegram's official developer portal. Add them as the Render service secrets TELEGRAM_API_ID and TELEGRAM_API_HASH on the telegram-bot-api private service.
2. Sync the Blueprint from this repository on Render. Set the bot worker's existing required secrets: BOT_TOKEN, DATABASE_URL, ENCRYPTION_KEY, ADMIN_ID, and NOTRACK_API_KEY.
3. Wait until the private Bot API service is healthy and the bot worker has the private TELEGRAM_API_BASE_URL value populated by the Blueprint.
4. Before migrating the bot token, disable the GitHub Actions workflow named Run free Telegram bot so it no longer polls Telegram's hosted API. Do not run two bot pollers during migration.
5. Run the one-time logout helper in an environment that has the bot's BOT_TOKEN:

   CONFIRM_TELEGRAM_LOGOUT=YES python -m apps.service.migrate_to_local_bot_api

6. Restart the Render bot worker if it has not connected automatically. Verify it receives a normal test message and then test with a document larger than 20 MB.

Important: the logOut step is a real one-time migration action. Do not run it before the private server and Render worker are ready. Never paste the bot token, API hash, or database credentials into a chat or commit them to Git.

## Current limitations

- 150 MB is the upload/download ceiling configured by this application, not an unlimited promise.
- AI only receives up to 20,000 extracted characters from a document. Larger documents are accepted but only the first extracted portion is analyzed.
- Supported formats are text-oriented documents listed above. ZIP archives, spreadsheets such as XLSX, images inside PDFs, and OCR are not included in this document-processing path.
- Large input files are downloaded and parsed on the Render worker's temporary disk; ensure the worker has enough free disk space.
- The regular GitHub Actions runner does not have access to Render's private network. The 150 MB path becomes active only after the bot runs on the Render worker with the local API connection.