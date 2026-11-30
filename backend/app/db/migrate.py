"""Safe idempotent production migration and LangGraph checkpointer initialization script."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys

from sqlalchemy import text

from app.agents.graph import close_all_checkpointer_pools, get_postgres_checkpointer
from app.core.config import BACKEND_DIR, configure_logging, settings
from app.core.database import engine

EXPECTED_HEAD_REVISION = "9f4a8e2c1b7d"
MIGRATION_ADVISORY_LOCK_ID = 78123401

configure_logging(debug=settings.DEBUG, log_level=settings.LOG_LEVEL)
logger = logging.getLogger("app.db.migrate")


async def _wait_for_postgres(max_attempts: int = 20, delay_seconds: float = 2.0) -> None:
    """Wait with bounded backoff until PostgreSQL accepts connections."""
    for attempt in range(1, max_attempts + 1):
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            logger.info("PostgreSQL readiness confirmed (attempt %s/%s).", attempt, max_attempts)
            return
        except Exception as exc:
            logger.warning(
                "Waiting for PostgreSQL readiness (%s/%s): %s",
                attempt,
                max_attempts,
                type(exc).__name__,
            )
            if attempt >= max_attempts:
                raise RuntimeError("PostgreSQL did not become ready within retry budget.") from exc
            await asyncio.sleep(delay_seconds)


async def _run_locked_migrations() -> None:
    """Acquire a PostgreSQL advisory lock, apply Alembic migrations, and init LangGraph checkpoints."""
    async with engine.connect() as raw_conn:
        # AUTOCOMMIT avoids holding an open virtualxid that blocks CREATE INDEX CONCURRENTLY in PostgresSaver.setup()
        lock_conn = await raw_conn.execution_options(isolation_level="AUTOCOMMIT")
        logger.info("Acquiring migration advisory lock id=%s.", MIGRATION_ADVISORY_LOCK_ID)
        await lock_conn.execute(text(f"SELECT pg_advisory_lock({MIGRATION_ADVISORY_LOCK_ID})"))
        try:
            logger.info("Running alembic upgrade head...")
            proc = await asyncio.to_thread(
                subprocess.run,
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=str(BACKEND_DIR),
                check=False,
                capture_output=True,
                text=True,
            )
            if proc.stdout.strip():
                logger.info("Alembic output: %s", proc.stdout.strip())
            if proc.returncode != 0:
                if proc.stderr.strip():
                    logger.error("Alembic error output: %s", proc.stderr.strip())
                raise RuntimeError(f"Alembic upgrade head exited with code {proc.returncode}.")

            version = await lock_conn.scalar(text("SELECT version_num FROM alembic_version"))
            if version != EXPECTED_HEAD_REVISION:
                raise RuntimeError(
                    f"Unexpected Alembic revision {version!r}; expected {EXPECTED_HEAD_REVISION!r}."
                )
            logger.info("Verified Alembic migration head revision=%s.", version)

            logger.info("Initializing LangGraph PostgreSQL checkpoint tables...")
            await asyncio.to_thread(get_postgres_checkpointer, settings.DATABASE_URL)
            close_all_checkpointer_pools()
            logger.info("LangGraph PostgreSQL checkpoint tables initialized successfully.")
        finally:
            await lock_conn.execute(text(f"SELECT pg_advisory_unlock({MIGRATION_ADVISORY_LOCK_ID})"))
            logger.info("Released migration advisory lock id=%s.", MIGRATION_ADVISORY_LOCK_ID)


async def run() -> None:
    """Execute full startup migration and checkpoint initialization without auto-seeding."""
    try:
        await _wait_for_postgres()
        await _run_locked_migrations()
    finally:
        close_all_checkpointer_pools()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run())
