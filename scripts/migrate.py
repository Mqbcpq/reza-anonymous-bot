"""Apply ordered SQL migrations with per-file transactions and a PostgreSQL advisory lock.

Run without --apply to preview pending migrations. Set DATABASE_URL in the environment.
"""
import argparse
from urllib.parse import urlsplit
import asyncio
from pathlib import Path

import asyncpg

from core.config import Settings


async def migrate(apply: bool) -> None:
    settings = Settings()
    database_url = settings.database_url.get_secret_value()
    host = urlsplit(database_url).hostname
    if host and "-pooler" in host:
        raise RuntimeError("Migrations require the direct, unpooled Neon DATABASE_URL.")
    ssl = None if host in {"localhost", "127.0.0.1"} else "require"
    pool = await asyncpg.create_pool(
        database_url,
        min_size=1,
        max_size=1,
        command_timeout=60,
        ssl=ssl,
    )
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                """CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    checksum TEXT NOT NULL,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )"""
            )
            await conn.execute("SELECT pg_advisory_lock(hashtext('reza-anonymous-bot-migrations'))")
            try:
                migration_dir = Path(__file__).resolve().parents[1] / "migrations"
                files = sorted(migration_dir.glob("[0-9][0-9][0-9]_*.sql"))
                applied_rows = await conn.fetch("SELECT version,checksum FROM schema_migrations")
                applied = {row["version"]: row["checksum"] for row in applied_rows}
                pending = []
                import hashlib

                for path in files:
                    content = path.read_text(encoding="utf-8")
                    checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
                    version = path.name
                    if version in applied:
                        if applied[version] != checksum:
                            raise RuntimeError(f"Applied migration checksum changed: {version}")
                        continue
                    pending.append((version, checksum, content))

                if not pending:
                    print("Database schema is up to date.")
                    return
                print("Pending migrations:")
                for version, _, _ in pending:
                    print(f" - {version}")
                if not apply:
                    print("Dry run only. Re-run with --apply after verifying the target database and backup.")
                    return

                for version, checksum, content in pending:
                    async with conn.transaction():
                        await conn.execute(content)
                        await conn.execute(
                            "INSERT INTO schema_migrations(version,checksum) VALUES($1,$2)",
                            version,
                            checksum,
                        )
                    print(f"Applied {version}")
            finally:
                await conn.execute("SELECT pg_advisory_unlock(hashtext('reza-anonymous-bot-migrations'))")
    finally:
        await pool.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview or apply database migrations.")
    parser.add_argument("--apply", action="store_true", help="Apply pending migrations; default is dry-run.")
    args = parser.parse_args()
    asyncio.run(migrate(args.apply))


if __name__ == "__main__":
    main()
