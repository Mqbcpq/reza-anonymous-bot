# Backup and restore runbook

## Automated encrypted backup

The `.github/workflows/encrypted-db-backup.yml` workflow runs weekly and can also be started manually. It:

1. Uses a **direct, unpooled** Neon connection.
2. Creates a PostgreSQL custom-format dump.
3. Encrypts the dump with GPG AES-256 before it is uploaded.
4. Decrypts it inside the same isolated runner and restores it into a disposable PostgreSQL service.
5. Uploads only the encrypted artifact, retained for 35 days.
6. Removes temporary dump files when the job exits.

The workflow deliberately fails closed if either secret is missing. Configure these GitHub repository Actions secrets before enabling it:

- `BACKUP_DATABASE_URL`: Neon direct connection string (hostname must not contain `-pooler`).
- `BACKUP_ENCRYPTION_KEY`: strong, randomly generated passphrase. Store a separate recovery copy in an approved password manager; losing it makes retained artifacts unusable.

Never place either value in this repository, workflow YAML, issue, or chat. Do not reuse the application encryption key as the backup passphrase.

## Recovery

1. Download the required `encrypted-neon-backup-<run-id>` artifact from GitHub Actions.
2. On a trusted machine with GPG and PostgreSQL client tools, decrypt it using the separately stored backup passphrase.
3. Restore first into an isolated PostgreSQL database using `pg_restore --no-owner --no-acl --exit-on-error`.
4. Verify the schema, migration history, user counts and application smoke tests.
5. Only after a restore rehearsal and an approved maintenance window should an operator plan any production recovery.

The workflow's disposable restore verifies that the dump is decryptable and restorable; it does not automatically overwrite the live Neon database.

## Recovery objectives and limitations

- Application-level encrypted dumps run weekly; the GitHub artifact retention is 35 days. This is not a 24/7 backup guarantee.
- Neon provider-managed point-in-time restore/branch history is an additional recovery layer whose retention depends on the active Neon plan and project settings. Verify it in the Neon console.
- Before a production migration, create or confirm a Neon restore point/branch and rehearse the migration on a disposable branch.
- Do not store plaintext database dumps in GitHub artifacts.
