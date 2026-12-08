"""Plain-language framing for pipeline FAILURE reasons (self-sufficiency kernel, 2026-07-10).

The cockpit's failure *scaffolding* (status, next_action, Decision-Card intro) is already plain Slovak, but the
actual WHY often arrived as RAW technical text — a release-smoke boot probe error, or the tail of the acceptance
script's stdout (``release_smoke_test.sh exit 1: <400 chars>``). A non-expert Manažér (Tibor/Nazar) can't read
that; today only Dedo (at a terminal, reading logs) could explain it. That is exactly the crutch the kernel
removes: the manager must SEE what failed + WHY, in plain language, IN the cockpit.

This module is the first slice of a plain-language framing layer: a DETERMINISTIC translator of the KNOWN raw
failure shapes into a plain-Slovak WHY, with a safe generic fallback for anything unrecognised. The raw string
is never discarded — the call sites keep it in ``payload.technical_detail`` so the FE can offer it under a
collapsible "Technický detail". Deterministic (not an AI turn) → reliable, instant, zero tokens; the richer
"AI explains the failure conversationally" model (conversation-as-foundation) folds in later on top of this.
"""

from __future__ import annotations

import re

#: Boot timeout shape: ``app did not boot / not responding within 120s: <probe error>`` (``_run_app_starts_smoke``).
_BOOT_TIMEOUT_RE = re.compile(r"within\s+(\d+)\s*s", re.IGNORECASE)

#: Prefix of a launch-check failure caused by a service that is down — exited non-zero, never settled, or restarted by
#: Docker during the check (``orchestrator._boot_leg``). The orchestrator writes it, :func:`failed_services` reads it
#: back, so the detail and the Manažér's headline never drift.
CONTAINER_FAILED = "kontajner zlyhal: "

#: One named service of that detail: ``egress (exit 1, dookola sa reštartuje)`` — the name before its parenthesis.
_FAILED_SERVICE_RE = re.compile(r"(?:^|, )([A-Za-z0-9][A-Za-z0-9._-]*) \(")


def failed_services(detail: str) -> list[str]:
    """The services a container-failure *detail* names, in its order; ``[]`` for any other detail."""
    text = (detail or "").strip()
    if not text.startswith(CONTAINER_FAILED):
        return []
    return _FAILED_SERVICE_RE.findall(text[len(CONTAINER_FAILED) :].split("\n", 1)[0])


#: DEV-545 — the checks of the sources before the start (nothing is built or started): their sentences begin so, and the
#: boot check composes them from these very words.
TEMPLATE_FRAME_INCOMPLETE = "Rám šablóny aplikácie nie je celý: "
GUIDE_CATALOG_INCOMPLETE = "Katalóg krokov Sprievodcu nie je úplný: "
#: DEV-672 — a setting of the customer the Manažér would read as a bare variable (no Slovak name, no group).
CUSTOMER_SETTINGS_UNNAMED = "Nastavenia zákazníka v .env.example nemajú názov či skupinu: "
SOURCE_CHECKS = (TEMPLATE_FRAME_INCOMPLETE, GUIDE_CATALOG_INCOMPLETE, CUSTOMER_SETTINGS_UNNAMED)


def is_source_check(raw: str) -> bool:
    """A failed check of the sources before the start — the app was not started, its sentence says what is missing."""
    return (raw or "").strip().startswith(SOURCE_CHECKS)


def humanize_release_failure(raw: str) -> str:
    """A plain-Slovak WHY clause for a raw release-smoke / boot / acceptance failure *detail*.

    Returns a lowercase-initial clause (no trailing period) meant to read after a dash, e.g.
    ``"Skúška spustenia — " + humanize_release_failure(detail)``. Pattern-matches the known raw shapes the
    engine produces; an unrecognised detail still yields a plain (never raw) fallback. The raw string stays
    available separately as the technical detail — this is only the human headline.
    """
    r = (raw or "").strip()
    low = r.lower()

    # INFRA / DEPLOYMENT-CONFIG cause (checked FIRST): docker/compose could not even bring the stack UP — a
    # missing env value, a port clash — so the app never started and NO check ever ran. Distinguished from a
    # genuine app boot/acceptance failure so the manager isn't told "some checks failed" (→ go fix the app)
    # when the real cause is the scaffold / deployment settings (→ complete the settings). The raw ``exit N``
    # shape would otherwise fall into the generic acceptance branch below and misattribute it to the app's code.
    if "interpolat" in low or "required variable" in low or "is not set" in low or "variable is not set" in low:
        return (
            "v nastavení nasadenia chýba potrebná hodnota (napríklad heslo k databáze) — "
            "nie je to chyba v kóde aplikácie"
        )
    if "port is already allocated" in low or "address already in use" in low or "bind for" in low:
        return "potrebný sieťový port už používa iný program — nie je to chyba v kóde aplikácie"

    # DEV-232: a service of the stack is down — name it. Without this the generic ``exit N`` branch below told the
    # Manažér „niektoré kontroly zlyhali“ although no check had run (Author Asistent's egress, 26.10.2026).
    services = failed_services(r)
    if services:
        return f"zlyhala služba {services[0]}" if len(services) == 1 else f"zlyhali služby {', '.join(services)}"

    # Boot never came up — the app (or its DB) failed to start within the boot window.
    if "did not boot" in low or "not responding within" in low:
        m = _BOOT_TIMEOUT_RE.search(low)
        if m:
            mins = max(1, round(int(m.group(1)) / 60))
            return f"aplikácia sa nespustila do {mins} min — štart aplikácie alebo databázy zlyhal"
        return "aplikácia sa nespustila — štart aplikácie alebo databázy zlyhal"

    # The web frontend container never began serving.
    if "not serving" in low:
        return "webové rozhranie sa nespustilo"

    # docker compose could not bring the stack UP (``up exit N: …`` from _run_release_smoke) — the containers
    # never started, so no app-level check ran. A STARTUP failure, not an acceptance-script failure (checked
    # BEFORE the generic ``exit N`` branch, which would otherwise misread the ``up exit`` as a failed check).
    if low.startswith("up exit"):
        return "aplikácia sa nespustila — kontajnery sa nepodarilo spustiť"

    # The acceptance script ran but some check did not pass (``release_smoke_test.sh exit N: …``).
    if "release_smoke_test" in low or re.search(r"\bexit\s+[1-9]", low):
        return "automatická skúška po spustení neprešla (niektoré kontroly zlyhali)"

    # Unrecognised — keep it plain (the raw detail is preserved as technical_detail by the caller).
    return "skúška po spustení zlyhala"


def release_failure_headline(raw: str) -> str:
    """The COMPLETE, capitalised manager-facing headline for a release-smoke FAIL — a full sentence, NOT the
    after-a-dash clause of :func:`humanize_release_failure`.

    v4.0.47 (honest framing): the engine collapses two very different outcomes into ONE smoke-FAIL signal —
    a real BOOT failure (the app never came up) AND a behavioural acceptance failure where the app DID boot
    (the Aktualizácie changelog gate: ``/api/v1/release-notes`` did not serve the current version, or the FE
    tab is missing). Telling the manager — and the AI-Agent fixer, whose brief carries this finding — "Aplikácia
    sa nespustila" for the SECOND case is false and sends everyone boot-debugging instead of at the failing
    check. This distinguishes them; the raw detail stays in ``technical_detail`` for the fixer either way."""
    r = (raw or "").strip()
    if is_source_check(r):
        return r  # DEV-545: already the Manažér's sentence — what the check of the sources found, nothing started
    low = r.lower()
    if low.startswith("aktualizácie"):
        # The app BOOTED — only the changelog (Aktualizácie) acceptance check failed. Say so honestly.
        return "Aplikácia sa spustila, ale kontrola Aktualizácie zlyhala — zoznam noviniek neukazuje aktuálnu verziu."
    clause = humanize_release_failure(r)
    return (clause[:1].upper() + clause[1:]) if clause else clause
