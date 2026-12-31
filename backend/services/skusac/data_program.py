"""The test data of a card that no screen can make, prepared by a program of the version's test set (DEV-1075).

29.12.2026, NEX DualBook 0.8.2 at MÁGERSTAV: seven cards of the VAT closing ended „Pre človeka“ — the ledger in UAT
starts on 1.12.2026, December can be closed only from 1.1.2027 and no earlier period exists. Others wanted a bank
movement without its pair or an invoice from NEX Genesis with the warning „chýba režim DPH“: states a person does not
make on the screens either.

So a card may name a program of the version's test set (``Príprava údajov: skuska/<meno>.py``), written by the agent
who built the change, beside the guide. Before the card, NEX Studio Visual runs it in the app's backend in the
customer's UAT installation — the app's own code makes the state, as :mod:`app_settings` changes the app's settings —
and Tester tries the card on it. The program says in its last line what it prepared; it ends with an error when it
could not. Its output passes through the run's secret filter before anyone reads it.
"""

from __future__ import annotations

import subprocess
from typing import Callable, Optional

from backend.config.settings import settings
from backend.services.skusac import accounts

#: What the card's result says when its data could not be prepared — the card was not tried.
NOT_PREPARED = (
    "Údaje karty sa nepodarilo pripraviť ({why}), preto ju Tester neskúšal — program skúšobnej sady treba opraviť vo "
    "verzii, alebo kartu vyskúša človek."
)
#: What the agent reads about its card when the data are ready.
PREPARED = "Údaje karty pripravil NEX Studio Visual pred kartou ({programs}): {said}"
NO_CONTAINER = "inštalácia UAT nemá kontajner backendu, v ktorom by program bežal"
MISSING = "program {path} v skúšobnej sade verzie nie je"
NOT_TEXT = "program {path} nie je text v UTF-8"
FAILED = "program {path} skončil chybou: {why}"
TIMED_OUT = "program {path} nedobehol do {seconds} sekúnd"
#: When a program prints nothing.
DONE = "hotovo"


class DataNotPrepared(Exception):
    """The card's data could not be prepared; the message says why, in a few words."""


class NoBackend(DataNotPrepared):
    """DEV-1129 — the UAT installation has no backend to run the program in: a fault of the installation, not of the
    project's test set — no ticket „Chýba príprava v UAT“ goes to the project for it."""


def prepare(container: Optional[str], programs: list[str], test_set: Callable[[], dict[str, bytes]], card: str) -> str:
    """Run the card's *programs* (paths in its test set) one after another in the app's backend *container*; what the
    last one said. Each gets ``{"card": <title>}`` on stdin.

    DEV-1309 — each runs as a file with the whole test set the card came from beside it (*test_set*: its files by
    name, ``skuska/<meno>``), the way the app's own tests run it: ``__file__`` and the files beside the program are
    there (:func:`accounts.run_app_program`).

    Raises:
        DataNotPrepared: no container, a program the set does not have or that is not text, or one that failed.
    """
    if container is None:
        raise NoBackend(NO_CONTAINER)
    files = test_set()
    for path in programs:
        content = files.get(path)
        if content is None:
            raise DataNotPrepared(MISSING.format(path=path))
        try:
            content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DataNotPrepared(NOT_TEXT.format(path=path)) from exc
    said = DONE
    for path in programs:
        seconds = settings.skusac_data_program_seconds
        try:
            said = accounts.run_app_program(container, files, path, {"card": card}, timeout=seconds) or DONE
        except accounts.AccountsUnavailable as exc:
            why = str(exc).split(": ", 1)[-1]
            raise DataNotPrepared(FAILED.format(path=path, why=why)) from exc
        except subprocess.TimeoutExpired as exc:
            raise DataNotPrepared(TIMED_OUT.format(path=path, seconds=seconds)) from exc
        except OSError as exc:
            raise DataNotPrepared(FAILED.format(path=path, why=exc.strerror or type(exc).__name__)) from exc
    return said
