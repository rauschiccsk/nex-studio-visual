"""DEV-660 — the cockpit does not freeze when coroutines hold every connection of the pool.

07.12.2026 18:15–18:27 UTC the backend stopped answering: the pool (5 + 10) was full of connections held by requests
that awaited the asyncio loop, and the loop's own thread stood in ``QueuePool._do_get`` — a background loop
(``_plane_follow_loop`` → ``version_tickets.review_due``) queried synchronously on it and waited for a connection that
only the loop could free (a stack dump of the running process, py-spy). A DualBook agent turn died of the same
timeout. The Director restarted it and, on the proposal of a lasting fix: „Súhlasím, založ tiket a implementuj.“

The rule pinned here: a checkout on the loop's thread never waits, however many connections coroutines hold — the
pool opens one at once (``db_max_overflow`` −1) and the database's ``max_connections`` stays the only bound.
"""

from __future__ import annotations

import asyncio
import time

from sqlalchemy import text

from backend.config.settings import settings
from backend.db import session as db_session

#: How long a checkout may take on the loop's thread — a pool that waits would take its whole timeout.
AT_ONCE_SECONDS = 1.0
#: The timeout given to the test's own engine: a pool that waits fails the test in seconds, not in 30.
WAIT_SECONDS = 2.0


def _held_beyond_any_cap() -> int:
    """More connections than the pool keeps — and than a capped pool would ever open."""
    cap = settings.db_pool_size + max(settings.db_max_overflow, 0)
    return cap + 5


async def _hold(engine, held: list, release: asyncio.Event) -> None:
    """A request as the cockpit runs one: a synchronous connection taken on the loop, then an await while holding it."""
    connection = engine.connect()
    connection.execute(text("SELECT 1"))
    held.append(connection)
    await release.wait()
    connection.close()


async def test_a_query_on_the_loop_gets_a_connection_at_once_while_coroutines_hold_every_one(test_engine):
    engine = db_session.build_engine(test_engine.url.render_as_string(hide_password=False), pool_timeout=WAIT_SECONDS)
    held: list = []
    release = asyncio.Event()
    holders = [asyncio.create_task(_hold(engine, held, release)) for _ in range(_held_beyond_any_cap())]
    try:
        while len(held) + sum(1 for t in holders if t.done()) < len(holders):
            await asyncio.sleep(0)
        assert len(held) == len(holders), "a holder got no connection — the pool made it wait"

        started = time.monotonic()
        with engine.connect() as connection:  # on the loop's thread, like _plane_follow_loop on 07.12.2026
            assert connection.execute(text("SELECT 1")).scalar() == 1
        waited = time.monotonic() - started

        assert waited < AT_ONCE_SECONDS, f"the loop's thread waited {waited:.1f} s for a connection"
    finally:
        release.set()
        await asyncio.gather(*holders, return_exceptions=True)
        engine.dispose()


def test_the_cockpits_own_engine_never_makes_a_checkout_wait():
    """The engine the cockpit runs on is built by the same function, from the same settings."""
    pool = db_session.engine.pool
    assert settings.db_max_overflow == -1
    assert pool._max_overflow == -1
    assert pool.size() == settings.db_pool_size
