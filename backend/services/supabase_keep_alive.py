"""
Keep the free Supabase project (sign-in and files) from pausing itself.

Supabase pauses a Free plan project whose database gets too few requests over 7 days; "a few user
requests to the database each day" is typically enough to prevent it
(https://supabase.com/docs/guides/platform/free-project-pausing). Our data lives in our own Postgres,
so on quiet weeks nothing touched Supabase's database, it paused, and nobody could sign in.
The /ready check doesn't help: Supabase's auth health endpoint doesn't read the database.

This can't wake a project that is already paused: restore that in the Supabase dashboard.
"""

import asyncio

from db.client import SupabaseClient, async_db
from utils.logger import logger

INTERVAL_SECONDS = 3 * 3600   # 8 rounds a day, 2 reads each


def _read_table() -> None:
    # The copy of our tables left in Supabase from before the database moved
    SupabaseClient.supabase().table("documents").select("id").limit(1).execute()


def _read_users() -> None:
    # Sign-in's own table, so this one still works if the old copy is ever dropped
    SupabaseClient.supabase().auth.admin.list_users(page=1, per_page=1)


async def ping() -> bool:
    """Make the small reads. True when at least one reached the database."""
    results = await asyncio.gather(async_db(_read_table), async_db(_read_users), return_exceptions=True)
    errors = [r for r in results if isinstance(r, Exception)]
    if len(errors) == len(results):
        logger.warning("[KeepAlive] Supabase didn't answer (sign-in is probably down; is the project paused?): "
                       f"{type(errors[0]).__name__}: {errors[0]}")
        return False
    return True


async def keep_alive_loop(interval_seconds: float = INTERVAL_SECONDS) -> None:
    """Background task started in main.py. The first round runs at once, so restarts never skip a day."""
    while True:
        try:
            await ping()
        except Exception as e:
            logger.warning(f"[KeepAlive] failed: {e}")
        await asyncio.sleep(interval_seconds)
