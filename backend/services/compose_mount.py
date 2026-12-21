"""DEV-828 — one reading of a compose ``volumes`` entry in short syntax: ``source:target[:mode]``.

A colon inside a variable reference belongs to the source, it is no separator:
``${ARCHIVE_HOST_DIR:-archive-unprepared}:/archive`` mounts the folder the variable names — or, unset, the volume
``archive-unprepared`` — at ``/archive``. 21.12.2026 the deploy rehearsal of NEX Archive 0.1.0 split that entry at
its first colon and asked Docker for a volume at „-archive-unprepared}“; Docker refused it („mount path must be
absolute“) and Verifikácia called it the application's failure. Every place of the cockpit that reads such an entry
reads it here, never with its own split.
"""

from __future__ import annotations

from typing import Optional


def short_parts(entry: str) -> list[str]:
    """The fields of a short-syntax entry, split at every colon outside a ``${…}`` reference."""
    parts: list[str] = []
    depth, start, i = 0, 0, 0
    while i < len(entry):
        if entry.startswith("${", i):
            depth += 1
            i += 2
            continue
        ch = entry[i]
        if ch == "}" and depth:
            depth -= 1
        elif ch == ":" and not depth:
            parts.append(entry[start:i])
            start = i + 1
        i += 1
    parts.append(entry[start:])
    return parts


def source(entry: str) -> Optional[str]:
    """The host side (a folder, a named volume or a variable) — ``None`` for an anonymous volume (``/data``)."""
    parts = short_parts(entry)
    return parts[0] if len(parts) >= 2 else None


def target(entry: str) -> str:
    """The path inside the container."""
    parts = short_parts(entry)
    return parts[1] if len(parts) >= 2 else parts[0]


def read_only(entry: str) -> bool:
    """Whether the entry's mode says ``ro``."""
    parts = short_parts(entry)
    return len(parts) >= 3 and "ro" in parts[2].split(",")
