"""DEV-767 — the bell: Dedo hears an agent's question the moment the agent asks it.

15.12.2026 Dedo proposed a watcher that would look for agents' questions every few minutes; the Director: „Toto sa mi
nepáči, budú dni, keď vôbec nebude žiadná taká otázka, a práca strážcu bude úplbe zbytočná.“ On the bell instead:
„Súhlasím, založ tikety a urob zvonček“ (16.12.2026).

Dedo keeps one connection open on his door (``/dedo/questions/bell``) and it waits — nothing runs while no question
comes. When an agent asks (``otazka_pre_deda``), :meth:`_Bell.ring` wakes every waiting connection and each sends Dedo
the questions he has not seen yet. The cockpit's backend is one process, so the ring needs no broker; it may come from
any thread (a test's, the agent tool's), so it reaches each listener through the listener's own event loop.
"""

from __future__ import annotations

import asyncio
import threading


class _Bell:
    """The connections Dedo holds open; :meth:`ring` wakes each of them."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._listeners: dict[asyncio.Queue, asyncio.AbstractEventLoop] = {}

    def listen(self) -> asyncio.Queue:
        """A waiting connection — call from its own coroutine; it gets an item on every ring."""
        queue: asyncio.Queue = asyncio.Queue()
        with self._lock:
            self._listeners[queue] = asyncio.get_running_loop()
        return queue

    def leave(self, queue: asyncio.Queue) -> None:
        with self._lock:
            self._listeners.pop(queue, None)

    @property
    def listening(self) -> bool:
        """Dedo holds the bell open — a question reaches him now, not at his next start."""
        with self._lock:
            return bool(self._listeners)

    def ring(self) -> None:
        """A question was stored: wake every waiting connection, from whichever thread asked."""
        with self._lock:
            listeners = list(self._listeners.items())
        for queue, loop in listeners:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, None)
            except RuntimeError:  # the connection's loop is gone — it cannot listen any more
                self.leave(queue)


bell = _Bell()
