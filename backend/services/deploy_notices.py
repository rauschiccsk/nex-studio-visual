"""DEV-992 — every sentence a deploy says carries its kind, decided where the sentence is written.

*Information* says what NEX Studio Visual did by itself, or left out on purpose while the installation runs — the
Manažér has nothing to do (drawn with ℹ, neutral). A *warning* says what the Manažér has to do, or what does not work
(drawn with ⚠, yellow). Director 29.12.2026: „Na obrazovke sú žlté varovania, sú to skutočne varovania alebo má to len
informatívny charakter. Ak je to informácia, s ktorým ja nič nemám robiť tak potom zobrazme to ako informáciu.“

A notice is still a ``str`` — every reader that compares, joins or stores the sentences keeps working; only its kind
rides along. A notice that reaches a deploy without a kind is logged as an error and drawn as a warning (nothing that
asks for a step is ever drawn as mere information), and the test suite fails the test that made one
(``tests/conftest.py``), so the rule needs no list of the places that write notices.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable

logger = logging.getLogger(__name__)

INFORMATION = "information"
WARNING = "warning"


class Notice(str):
    """A sentence of a deploy for the Manažér, with its kind."""

    kind = ""


class _Information(Notice):
    kind = INFORMATION


class _Warning(Notice):
    kind = WARNING


def information(text: str) -> Notice:
    """What NEX Studio Visual did by itself, or left out on purpose, while the installation runs."""
    return _Information(text)


def warning(text: str) -> Notice:
    """What the Manažér has to do, or what does not work."""
    return _Warning(text)


def warnings_of(texts: Iterable[str]) -> list[Notice]:
    """The sentences of a check that reports only what is wrong, each a warning."""
    return [warning(text) for text in texts]


#: The notices that reached a deploy without their kind — the guard of the test suite reads and empties it.
unkinded: list[str] = []


def kind_of(notice: str) -> str:
    """The notice's kind; one without it is logged, kept for the guard and taken as a warning."""
    if isinstance(notice, Notice) and notice.kind:
        return notice.kind
    unkinded.append(notice)
    logger.error("A deploy notice without its kind (DEV-992), drawn as a warning: %s", notice[:120])
    return WARNING


def checked(notices: Iterable[str]) -> list[str]:
    """The notices as they are, each asked for its kind — where the provisioner and a deploy hand them on."""
    found = list(notices)
    for notice in found:
        kind_of(notice)
    return found


def apart(notices: Iterable[str]) -> tuple[list[str], list[str]]:
    """``(warnings, information)``, each in the order it was said, as plain sentences to store and serve."""
    warnings: list[str] = []
    information_: list[str] = []
    for notice in notices:
        (information_ if kind_of(notice) == INFORMATION else warnings).append(str(notice))
    return warnings, information_
