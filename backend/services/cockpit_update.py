"""DEV-579 — an update of NEX Studio Visual is announced before the backend restarts.

Director 01.12.2026, to the question what happens to the screens: „…a čo ak zmena sa týka ja frontendu?“ — to the
proposal: „Súhlasím“.

``scripts/deploy-prod.sh`` waits only for the deploys to customers that run — a restart would cut them in half (an
agent's turn outlives it, DEV-577; Verifikácia and Poradca run again, DEV-578). Right before the restart it announces
the update by a file in this container's own ``/tmp``: from then on no new deploy starts, and every open window says
the update is coming. The new container starts without the file — the announcement dies with the backend it was made
to, and a script that stops before the restart takes it back.
"""

from __future__ import annotations

from pathlib import Path

#: Written by ``scripts/deploy-prod.sh`` (``docker exec … touch``) right before the backend restarts.
FLAG = Path("/tmp/nex-studio-visual-update")

#: Why a deploy does not start now — said on the screen and as the refusal.
UPDATING = "NEX Studio Visual sa o chvíľu aktualizuje — nasadenie spusti, keď sa aktualizácia skončí."


def announced() -> bool:
    """Whether an update of NEX Studio Visual is about to restart this backend."""
    return FLAG.exists()
