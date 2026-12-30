"""Service layer for :class:`~backend.db.models.system_settings.SystemSetting`.

Runtime-mutable ICC-wide configuration. Known keys are registered in
:data:`DEFAULT_SETTINGS` so a fresh install resolves them without a
seed migration — the first time someone edits a value through the
Settings page, a row appears in ``system_settings`` and from then on
the DB value wins.

All methods accept ``db: Session`` as the first argument and only ever
call ``session.flush()`` — transaction commit is the router's
responsibility.

Beyond the CRUD, this module exposes typed helpers
(``get_str`` / ``get_int`` / ``get_float`` / ``get_bool``) that service
and route code uses to replace previously hard-coded constants. Each
helper is backed by a 30-second process-local cache so hot paths (port
validation, timeouts resolved per request) don't hit the DB on every
call; :func:`invalidate_cache` is called from :func:`upsert` so a
Settings-UI edit becomes visible immediately.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.errors import NotFoundError
from backend.db.models.foundation import User
from backend.db.models.system_settings import SystemSetting
from backend.schemas.system_setting import SystemSettingCategoryRead, SystemSettingRead, SystemSettingValueType


@dataclass(frozen=True)
class _Category:
    """DEV-1110 — a section of Nastavenia → Systém: its Slovak name and a sentence or two under it."""

    label: str
    description: str


#: DEV-1110 — the sections of Nastavenia → Systém, in the order the page draws them. Every setting below names one of
#: these beside its own definition (``_Default.category``) and the page draws its sections from what the API returns —
#: no list of key prefixes on the page any more. That list let 9 of 33 settings fall out of every named section
#: („Tester UAT — behy naraz“ among them, 30.12.2026); the Director on fixing the cause: „Súhlasím“. The ids stay the
#: ones the page put in its address (``?kategoria=…``), so a link to a section keeps working.
CATEGORIES: dict[str, _Category] = {
    # The dial has its own control at the top of the tab (``AutonomyDialPanel``), so this section is drawn by it.
    "autonomy": _Category(
        label="Miera autonómie",
        description="Ako často sa Staviteľ zastaví a počká na schválenie Manažéra.",
    ),
    "poradca": _Category(
        label="Poradca",
        description=(
            "Koľko otázok Poradcu smie bežať naraz v celom NEX Studio Visual a koľko kôl si Staviteľ a Poradca "
            "smú vymeniť, kým sa NEX Studio Visual obráti na Manažéra."
        ),
    ),
    "skusac": _Category(
        label="Tester UAT",
        description="Koľko behov Testera UAT smie bežať naraz v celom NEX Studio Visual.",
    ),
    "pipeline": _Category(
        label="Priebeh / AI",
        description=(
            "Hranice týždenného limitu predplatného Claude, limit tokenov na stavbu a pripomienka stavby, ktorá "
            "čaká na Manažéra."
        ),
    ),
    "github": _Category(
        label="GitHub",
        description=(
            "Integrácia s GitHubom — cieľová organizácia, ochrana hlavnej vetvy a časový limit volaní GitHub API."
        ),
    ),
    "auth": _Category(
        label="Autentifikácia",
        description="Ako dlho platí prihlásenie.",
    ),
    "ports": _Category(
        label="Rozsah portov",
        description=(
            "Rozsah portov prideľovaných projektom, veľkosť bloku jedného projektu a rozsahy vyhradené pre systémy "
            "spravované mimo NEX Studio Visual. Zmena má dosah len na nové projekty."
        ),
    ),
    "paths": _Category(
        label="Cesty a šablóny",
        description=(
            "Kam sa pri vytvorení projektu uloží jeho zdrojový kód a znalostná báza („{slug}“ sa nahradí názvom "
            "projektu) a ktorý skript založí jeho priečinok."
        ),
    ),
    "metrics": _Category(
        label="Náklady (koeficient, mzdy)",
        description=(
            "Jeden koeficient tokeny → minúty ľudskej práce (platí pre všetky fázy aj pre externé náklady) a hodinová "
            "mzda za fázu a za externé náklady. Ceny modelov sa nezadávajú — NEX Studio Visual ich zistí z ťahov, "
            "ktoré zaplatil Claude Code, a ukáže ich v Nákladoch aj s kurzom. 0 = nenastavené → údaj sa nezobrazí "
            "namiesto vymysleného čísla."
        ),
    ),
    "billing": _Category(
        label="Fakturácia vývoja",
        description=(
            "Sadzby, za ktoré účtujeme zákazníkovi dodaný vývoj podľa súpisu dodaných tokenov (Náklady → verzia): kód "
            "a skúšky jednou sadzbou, dokumentácia vlastnou, a zľavy podľa druhu úlohy. 0 = nenastavené → súpis sa dá "
            "pozrieť, ale nie vydať."
        ),
    ),
}


@dataclass(frozen=True)
class _Default:
    """Service-layer default for a known setting key.

    ``label`` (human Slovak name), ``unit`` (optional suffix hint) and ``category`` (DEV-1110 — the id of the section
    in :data:`CATEGORIES` the Settings page draws it in) are registry-only presentation metadata — they are NEVER
    stored per-row; the read path always sources them from here so a stored override still shows the current Slovak
    label/description/unit and stays in its section. ``category`` has no default on purpose: a setting cannot be
    registered without saying where it is drawn.
    """

    value: str
    description: str
    label: str
    category: str
    value_type: SystemSettingValueType = "string"
    unit: str = ""


#: Known settings + their defaults. A row in ``system_settings`` overrides
#: these at runtime; when no row exists, the default is returned with
#: ``is_default=True``. Type hints are casted on read by the typed
#: helpers further down.
DEFAULT_SETTINGS: dict[str, _Default] = {
    # ── Pripomienka čakajúcej stavby (DEV-152) ─────────────────────────
    "build_reminder_after_days": _Default(
        value="2",
        value_type="int",
        label="Pripomienka čakajúcej stavby",
        category="pipeline",
        unit="dní",
        description=(
            "Stavba, ktorá čaká na Manažéra dlhšie ako tento počet dní, mu pripomenie na Telegrame, od kedy čaká "
            "a čo treba — a potom znova po každom ďalšom takom intervale, kým niekto nekoná. Stavbu, ktorú Manažér "
            "pozastavil sám, nepripomína."
        ),
    ),
    # ── Poradca (ICCINT-167) ────────────────────────────────────────
    # How many Poradca questions may run at once in the whole cockpit. They all draw on one Claude subscription
    # with a weekly limit — the same one as the builds; the next question waits and the person sees why.
    "poradca_max_concurrent": _Default(
        value="3",
        value_type="int",
        label="Poradca — otázky naraz",
        category="poradca",
        unit="otázok",
        description=(
            "Koľko otázok Poradcu smie bežať naraz v celom NEX Studio Visual. Ďalšia počká, kým sa miesto uvoľní. "
            "Poradca čerpá z toho istého predplatného Claude ako stavby."
        ),
    ),
    # ── Tester UAT (DEV-999) ─────────────────────────────────────────
    # How many runs go at once in the whole cockpit — each holds a browser (2 GB, 2 CPUs) and an agent (1 GB). Director
    # 29.12.2026: „…musí to vedieť robiť paralelne ako sa robia aj ostatné úkoly.“ Eight measured on ANDROS the same
    # day: 80 CPUs and 113 GB of memory free, so eight runs take at most 24 GB and 16 CPUs. DEV-1126 — the apps of one
    # customer are tried at once; a run waits only for a run it meets there (``runner.meets``). Director 30.12.2026:
    # „Čo treba spraviť aby bolo možné paralelne testovať rôzne aplikácie pre tú istú firmu?“
    "skusac_max_runs": _Default(
        value="8",
        value_type="int",
        label="Tester UAT — behy naraz",
        category="skusac",
        unit="behov",
        description=(
            "Koľko behov Testera UAT smie bežať naraz v celom NEX Studio Visual. Rôzne aplikácie toho istého "
            "zákazníka sa skúšajú naraz; beh počká len na beh tej istej aplikácie a na beh aplikácie, s ktorou je u "
            "zákazníka prepojená — NEX Manager zákazníka, NEX Knowledge, z ktorej číta, alebo aplikácia, na ktorú sa "
            "pripája. Ďalší beh počká v rade, kým sa miesto uvoľní; zmena platí hneď. Každý beh drží prehliadač a "
            "agenta a čerpá z toho istého predplatného Claude ako stavby."
        ),
    ),
    # ── Limit predplatného Claude (DEV-830) ─────────────────────────────
    # The bar in the top bar. Director 21.12.2026: „zelená, pokiaľ indikátor je pred hranicou, modrá ak prekročí
    # hranicu, žltá po prekročení 75 % a červená po 95 %“ — the two thresholds are here, not in the code.
    "subscription_usage_yellow_percent": _Default(
        value="75",
        value_type="int",
        label="Limit predplatného — žltá",
        category="pipeline",
        unit="%",
        description=(
            "Keď využitie týždenného limitu predplatného Claude prekročí túto hranicu, pruh vpravo hore je žltý."
        ),
    ),
    "subscription_usage_red_percent": _Default(
        value="95",
        value_type="int",
        label="Limit predplatného — červená",
        category="pipeline",
        unit="%",
        description=(
            "Keď využitie týždenného limitu predplatného Claude prekročí túto hranicu, pruh vpravo hore je červený."
        ),
    ),
    "subscription_usage_check_interval_seconds": _Default(
        value="60",
        value_type="int",
        label="Limit predplatného — Prekontroluj teraz",
        category="pipeline",
        unit="sekúnd",
        description=(
            "„Prekontroluj teraz“ spustí krátky beh Claude, len keď je posledné meranie staršie ako tento počet "
            "sekúnd; inak ukáže posledné meranie."
        ),
    ),
    # ── Dohoda Staviteľa a Poradcu (DEV-540) ───────────────────────────
    # How many rounds the Staviteľ and Poradca may take to settle a question, the Špecifikácia or the plan before
    # the cockpit asks the Manažér. Director 28.11.2026: „Takto to môže pokračovať 5 krát - toto je default počet by
    # som chcel mať v Nastaveniach.“
    "dohoda_kola": _Default(
        value="5",
        value_type="int",
        label="Dohoda Staviteľa a Poradcu — počet kôl",
        category="poradca",
        unit="kôl",
        description=(
            "Koľkokrát si Staviteľ a Poradca smú vrátiť otázku, Špecifikáciu alebo plán, kým sa dohodnú, a koľko "
            "opráv po Verifikácii smú spustiť za sebou. Keď sa nedohodnú ani po tomto počte kôl, alebo nález "
            "Auditora neodstráni ani posledná oprava, NEX Studio Visual sa obráti na Manažéra a ukáže mu obe pozície."
        ),
    ),
    # ── ICC ─────────────────────────────────────────────────────────
    "github_org": _Default(
        value="rauschiccsk",
        label="GitHub organizácia",
        category="github",
        unit="",
        description=(
            "Organizácia na GitHube, pod ktorou vznikajú repozitáre projektov. Predvyplní adresu na "
            'formulári nového projektu (v tvare „organizácia/názov-projektu") a použije sa aj tam, kde '
            "adresa chýba — pri zakladaní priečinka projektu, registrácii CI runnera a ochrane hlavnej vetvy."
        ),
    ),
    # DEV-37: GitHub refuses branch protection on a private repository below GitHub Pro (measured 09.10.2026 on
    # nex-inbox, nex-manager, nex-websites: „Upgrade to GitHub Pro or make this repository public …"), and every
    # repository the cockpit creates is private. Off until the plan allows it; then this one switch makes the
    # new-project form offer „Chrániť hlavnú vetvu" again — no code change.
    "github_private_branch_protection": _Default(
        value="false",
        value_type="bool",
        label="Ochrana vetvy pri súkromnom repozitári",
        category="github",
        unit="",
        description=(
            "Zapni, keď GitHub plán dovolí chrániť hlavnú vetvu súkromného repozitára (GitHub Pro alebo vyšší). "
            "Kým je vypnuté, formulár nového projektu voľbu „Chrániť hlavnú vetvu“ zašedne a povie prečo."
        ),
    ),
    # ── Miera autonómie — the autonomy dial (v2.0.0, CR-V2-008 / AUTON-1, AUTON-6) ──
    # GLOBAL default level of the 4-level Miera autonómie dial — how often the AI Agent
    # stops at a schvaľovací bod for the Manažér's approval (design §2.3). The four presets:
    #   * ``plna``               — Plná autonómia: runs the whole build non-stop.
    #   * ``len_na_konci``       — Len na konci: stops only when the build is verified/done.
    #   * ``pri_klucovych_bodoch`` — Pri kľúčových bodoch: stops after Návrh + at build-done.
    #   * ``po_kazdej_faze``     — Po každej fáze: stops after each dial-governed phase
    #                              (Návrh / Programovanie / Verifikácia) for maximum control.
    # This is the GLOBAL layer of the AUTON-6 resolution order (per-build → per-project →
    # global, first non-NULL wins): the per-project (``projects.miera_autonomie``) and
    # per-build (``pipeline_state.miera_autonomie``) nullable columns override it; NULL there
    # inherits this default. Two stops are ALWAYS outside the dial regardless of level: the
    # Špecifikácia approval (end of Príprava) and deploy (UAT/PROD) — see the orchestrator
    # evaluator. The dial also scales the Auditor's depth (OQ-9) and sets fast-fix = full-auto.
    "miera_autonomie": _Default(
        value="plna",
        label="Miera autonómie",
        category="autonomy",
        unit="",
        description=(
            "Ako často sa Staviteľ zastaví a počká na tvoje schválenie: plná / len na konci / "
            "pri kľúčových bodoch / po každej fáze. Dá sa prepísať pre jednotlivý projekt aj "
            "konkrétnu stavbu."
        ),
    ),
    # ── Token-stop poistka — the spine's runtime-mutable build stop (STEP 1, REDESIGN §9) ──
    # GLOBAL cap on how many MILLIONS of tokens a Programovanie build may spend before the engine
    # cooperatively PAUSES at the next task boundary and (for an away Manažér) nudges via Telegram — the
    # Manažér then reads the token-limit state and decides whether to continue (``pokracovat``). 0 = no
    # stop (the partner runs in one go, the pre-spine behaviour). Dynamic by design: when Anthropic
    # changes its token policy the Manažér edits this ONE value in Nastavenia → Systém, no code change.
    # GLOBAL-only for the spine (per-project/per-build override columns are left UNBUILT — the proven
    # 074 dial pattern is documented for later); default '0' keeps every existing v2 PROD project
    # byte-identical (non-stop). The append-only PipelineMessage log IS the token ledger
    # (``pipeline_metrics.aggregate_pipeline_usage``) — no new counter, no migration (a row appears only
    # on the first Settings edit; until then get_int returns this default 0).
    "programovanie_token_stop_millions": _Default(
        value="0",
        value_type="int",
        label="Limit tokenov na stavbu",
        category="pipeline",
        unit="mil. tokenov",
        description=(
            "Keď spotreba tokenov počas programovania prekročí túto hranicu, systém sa slušne "
            "zastaví na najbližšej hranici úlohy a upozorní ťa. 0 = bez limitu (beží naraz)."
        ),
    ),
    # ── GitHub ──────────────────────────────────────────────────────
    # Read on the create/validate/delete-repo paths — see
    # ``backend.api.routes.projects`` (``system_setting_service.get_int(db,
    # "github_api_timeout_seconds")``) and the ``_DEFAULT_GITHUB_API_TIMEOUT``
    # fallback in ``backend.services.github_validation``.
    "github_api_timeout_seconds": _Default(
        value="10",
        value_type="int",
        label="Časový limit GitHub API",
        category="github",
        unit="sekúnd",
        description="Časový limit HTTP volaní na GitHub (overenie, vytvorenie a zmazanie repozitára).",
    ),
    # ── RETIRED: the "Priebeh / AI" category ────────────────────────
    # Five keys used to live here — ``claude_stream_timeout_seconds``,
    # ``claude_design_doc_timeout_seconds``, ``claude_task_plan_timeout_seconds``,
    # ``conversation_history_limit`` and ``design_doc_max_chars`` — each with a
    # Slovak label, a unit and a description promising a concrete effect. NO code
    # read any of them: a full-repo search finds every one of the five only in
    # this registry and in prose ABOUT it. They were a settings screen wired to
    # nothing, and turning any dial did precisely nothing.
    #
    # They are removed rather than wired up, because the consumers their
    # descriptions promise no longer exist in v4:
    #   * ``claude_stream_timeout_seconds`` — ``run_claude_stream``
    #     (claude_subprocess.py, since deleted as dead code) had no production caller; the live agent
    #     path is ``claude_agent.py``, whose backstop is the env-level
    #     ``Settings.claude_invoke_timeout``, not this key.
    #   * ``claude_design_doc_timeout_seconds`` / ``design_doc_max_chars`` —
    #     nothing generates or injects BEHAVIOR.md / DESIGN.md any more; the
    #     agent reads project files itself through its own tools.
    #   * ``claude_task_plan_timeout_seconds`` — the task plan is built by the
    #     orchestrator's agent dispatch, which is governed by the same
    #     ``claude_invoke_timeout``.
    #   * ``conversation_history_limit`` — there is no Architekt conversation
    #     loader to limit; the spine's conversation is the PipelineMessage log.
    # Inventing a consumer to justify a dial would be worse than deleting it.
    #
    # ``github_api_timeout_seconds`` — the one key in that block that IS read — stands in
    # the "GitHub" section, where it has always belonged. (DEV-1110: the "Priebeh / AI"
    # section is drawn again — it holds the limits of the subscription and the build.)
    # ── Auth ────────────────────────────────────────────────────────
    "access_token_expire_minutes": _Default(
        value="480",
        value_type="int",
        label="Platnosť prihlásenia",
        category="auth",
        unit="minút",
        description="Ako dlho platí prihlásenie, kým sa musíš znova prihlásiť (480 = 8 hodín).",
    ),
    # ── Ports (ICC Port Registry v2 / D-020) ───────────────────────
    "port_range_min": _Default(
        value="10100",
        value_type="int",
        label="Najnižší port pre projekty",
        category="ports",
        unit="",
        description=(
            "Najnižšie číslo portu, ktoré NEX Studio Visual prideľuje projektom. "
            "Zmena za behu je riziková pre existujúce nasadenia."
        ),
    ),
    "port_range_max": _Default(
        value="14999",
        value_type="int",
        label="Najvyšší port pre projekty",
        category="ports",
        unit="",
        description="Najvyššie číslo portu v rozsahu pre komerčné projekty.",
    ),
    "port_block_size": _Default(
        value="10",
        value_type="int",
        label="Veľkosť bloku portov",
        category="ports",
        unit="portov",
        description=(
            "Koľko portov dostane jeden projekt. Štandard: bloky po 10 (backend / frontend / databáza + 7 rezervných)."
        ),
    ),
    # ── Path templates ─────────────────────────────────────────────
    "default_source_path_template": _Default(
        value="/opt/projects/{slug}",
        label="Predvolené umiestnenie zdrojového kódu",
        category="paths",
        unit="",
        description=(
            'Kam sa štandardne uloží zdrojový kód projektu. „{slug}" sa nahradí názvom projektu. '
            "Musí zostať priamo v /opt/projects/ — motor tam hľadá pravidlá agentov aj spúšťa ich prácu, "
            "takže projekt založený inde by vznikol bez pravidiel a spadol by až pri prvom spustení agenta."
        ),
    ),
    "default_kb_path_template": _Default(
        value="/home/icc/knowledge/projects/{slug}",
        label="Predvolené umiestnenie znalostnej bázy",
        category="paths",
        unit="",
        description="Predvolený priečinok pre živé dokumenty jednotlivého projektu.",
    ),
    # Default stays EMPTY on purpose — the whole test suite creates projects in this mode. What used
    # to be dangerous was not the empty value but the SILENCE: a fresh or forked install founded a
    # hollow project (no workspace, charters, git or CI — every downstream step has its own skip
    # branch) and reported 201 Created. `invoke_init_script` now refuses that case out loud instead,
    # so an unconfigured install cannot quietly produce a project that will fail at first build.
    "template_init_script_path": _Default(
        value="",
        label="Cesta k inicializačnému skriptu šablóny",
        category="paths",
        unit="",
        description=(
            "Úplná cesta k skriptu init.sh, ktorý pri vytvorení projektu založí jeho priečinok "
            "a základné súbory. Prázdne = automatické zakladanie je vypnuté — vtedy sa projekt "
            "vytvorí BEZ pracovného priečinka a dá sa použiť len na už existujúci projekt na disku."
        ),
    ),
    "template_init_timeout_seconds": _Default(
        value="60",
        value_type="int",
        label="Časový limit inicializácie šablóny",
        category="paths",
        unit="sekúnd",
        description=(
            "Najdlhší čas na dobehnutie skriptu init.sh. Bežné založenie trvá do 5 sekúnd; "
            "60 pokrýva prvé vytváranie priečinkov a Docker."
        ),
    ),
    # Default stays EMPTY on purpose — see the long note below. What was dangerous was never the
    # empty value itself but that empty read as "everything else is free": port availability used to
    # be computed from the cockpit's own `projects` table alone, so with no reservations declared
    # NOTHING outside this database was considered. That is how the cockpit recorded nex-websites on
    # frontend port 10111 while the container `nex-manager-frontend` had been publishing 10111 for
    # twelve days. Inventing a plausible-looking default range here would NOT have caught that and
    # would permanently block ports that later come free — a guess dressed as a guard. Instead
    # `port_registry` now consults the HOST (Docker published-port map + bind probe) on every check,
    # and `reserved_ranges_status()` reports `configured=False` for this empty value so the project
    # forms show the operator, in words, that no external reservation is declared and what the
    # remaining blind spot is (a service that is currently stopped, or does not run under Docker).
    "reserved_port_ranges": _Default(
        value="",
        label="Rezervované rozsahy portov",
        category="ports",
        unit="",
        description=(
            "Rozsahy portov vyhradené pre systémy spravované mimo NEX Studio Visual (oddelené čiarkou, "
            'napr. „10110-10159"). Z týchto rozsahov systém port nepridelí. '
            "Prázdne = žiadne rezervácie: vtedy sa NEX Studio Visual spolieha len na vlastnú evidenciu "
            "projektov a na porty, ktoré práve teraz drží Docker na tomto stroji. Službu, ktorá je "
            "dočasne vypnutá alebo nebeží v Dockeri, takto nezistí — pre tie si rozsah dopíš sem."
        ),
    ),
    # ICCINT-168: no hand-entered model prices (``api_price_*``) any more — Náklady price spend with the list
    # read from turns Claude Code paid for (``services.model_pricing``), with the ECB rate stored beside it.
    # ── Metrics / Náklady — agent-vs-human model (v2 per-phase basis, CR-V2-029; CR-V2-063) ────────
    # The v1 11 per-role keys (metrics_minutes_per_mtok_{coordinator,designer,customer,implementer,
    # auditor} + metrics_hourly_wage_{coordinator,designer,customer,implementer,auditor,director}) and
    # the now-dead director-rate (metrics_director_minutes_per_human_role_hour) are RETIRED here — the
    # v2 AI-Agent + Auditor engine has no fixed roles, only the visible build phases (COMPARISON_PHASES
    # derives from STAGE_VALUES — 5 today), and the priced Director overhead is gone (the Manažér
    # overhead is info-only now).
    #
    # CR-V2-063 collapsed the five per-PHASE token→minutes coefficients into ONE key: five copies of the
    # same hand-entered number only drifted apart (the two live cockpits reached 50–70 vs 600 and
    # produced opposite verdicts from one engine), and the Manažér calibrated a single 600 on a real
    # project. The registry therefore carries ONE coefficient + SIX wages (5 phases + externe) —
    # wages genuinely differ per phase, the token→minutes conversion does not.
    #
    # Token→minutes conversion (human-time): minutes of equivalent human work per 1,000,000 total tokens
    # (IN+OUT). 0 = unset → every human-time/cost figure is null (never fabricated).
    "metrics_minutes_per_mtok": _Default(
        value="600",
        value_type="float",
        label="Ľudský čas — koeficient",
        category="metrics",
        unit="min / mil. tokenov",
        description=(
            "Koľko minút ľudskej práce zodpovedá 1 miliónu tokenov. Platí rovnako pre všetky fázy aj "
            "pre externé náklady. 0 = nenastavené → ľudské stĺpce sa nezobrazia."
        ),
    ),
    # Per-phase hourly wage (currency-agnostic) for the human-cost side (human-time × wage). 0 = unset → null.
    "metrics_hourly_wage_priprava": _Default(
        value="0.0",
        value_type="float",
        label="Hodinová mzda — fáza Príprava",
        category="metrics",
        unit="€ / hod",
        description=(
            "Hodinová mzda ľudskej práce pre fázu Príprava (na výpočet ľudského nákladu). "
            "0 = nenastavené → nezobrazí sa."
        ),
    ),
    "metrics_hourly_wage_navrh": _Default(
        value="0.0",
        value_type="float",
        label="Hodinová mzda — fáza Návrh",
        category="metrics",
        unit="€ / hod",
        description="Hodinová mzda ľudskej práce pre fázu Návrh. 0 = nenastavené → nezobrazí sa.",
    ),
    # CR-1 (nex-studio-visual): per-phase wage for the Vizuál phase (see the rate key above).
    "metrics_hourly_wage_vizual": _Default(
        value="0.0",
        value_type="float",
        label="Hodinová mzda — fáza Vizuál",
        category="metrics",
        unit="€ / hod",
        description="Hodinová mzda ľudskej práce pre fázu Vizuál. 0 = nenastavené → nezobrazí sa.",
    ),
    "metrics_hourly_wage_programovanie": _Default(
        value="0.0",
        value_type="float",
        label="Hodinová mzda — fáza Programovanie",
        category="metrics",
        unit="€ / hod",
        description="Hodinová mzda ľudskej práce pre fázu Programovanie. 0 = nenastavené → nezobrazí sa.",
    ),
    "metrics_hourly_wage_verifikacia": _Default(
        value="0.0",
        value_type="float",
        label="Hodinová mzda — fáza Verifikácia",
        category="metrics",
        unit="€ / hod",
        description="Hodinová mzda ľudskej práce pre fázu Verifikácia. 0 = nenastavené → nezobrazí sa.",
    ),
    # CR-V2-063: the sixth wage — for the manually entered external cost row (work the cockpit cannot
    # meter: Dedo in the terminal, a developer working directly). Not a build phase, hence its own key.
    "metrics_hourly_wage_externe": _Default(
        value="0.0",
        value_type="float",
        label="Hodinová sadzba — Externé náklady",
        category="metrics",
        unit="€ / hod",
        description="Sadzba pre ručne zadané externé náklady. 0 = nenastavené → nezobrazí sa.",
    ),
    # DEV-50 — invoicing development by delivered tokens (Director 10.10.2026): code and tests share one rate,
    # documentation has its own, lower one. 0 = not set → a statement is shown but cannot be issued.
    "billing_rate_code": _Default(
        value="0.0",
        value_type="float",
        label="Sadzba fakturácie — kód a skúšky",
        category="billing",
        unit="€ / 1 000 tokenov",
        description=(
            "Koľko účtujeme zákazníkovi za 1 000 tokenov dodaného kódu a skúšok (súpis dodaných tokenov). "
            "0 = nenastavené → súpis sa dá pozrieť, ale nie vydať."
        ),
    ),
    "billing_rate_docs": _Default(
        value="0.0",
        value_type="float",
        label="Sadzba fakturácie — dokumentácia",
        category="billing",
        unit="€ / 1 000 tokenov",
        description=(
            "Koľko účtujeme zákazníkovi za 1 000 tokenov dodanej dokumentácie (špecifikácia, návrh, plán úloh, "
            "poznámky k vydaniu). 0 = nenastavené → súpis sa dá pozrieť, ale nie vydať."
        ),
    ),
    # DEV-75 — the discount of each billing category of a task (Director 12.10.2026): a fix of an error in delivered
    # code is a warranty fix and a gift an attention of ICC — both on the invoice at full value with a 100 % discount.
    # A version may have its own on its statement.
    "billing_discount_bug": _Default(
        value="100",
        value_type="float",
        label="Zľava — oprava chyby",
        category="billing",
        unit="%",
        description=(
            "Zľava na súpise dodávky pre úlohy, ktoré opravujú chybu v kóde, ktorý sme už dodali (záručná oprava). "
            "Zákazník vidí plnú hodnotu aj zľavu. Verzia môže mať vlastnú."
        ),
    ),
    "billing_discount_request": _Default(
        value="0",
        value_type="float",
        label="Zľava — požiadavka zákazníka",
        category="billing",
        unit="%",
        description=(
            "Zľava na súpise dodávky pre úlohy, ktoré robia to, čo si zákazník vyžiadal. Verzia môže mať vlastnú."
        ),
    ),
    "billing_discount_gift": _Default(
        value="100",
        value_type="float",
        label="Zľava — dar",
        category="billing",
        unit="%",
        description=(
            "Zľava na súpise dodávky pre úlohy, ktoré ICC dáva zákazníkovi ako pozornosť. Zákazník vidí plnú "
            "hodnotu aj zľavu. Verzia môže mať vlastnú."
        ),
    ),
}

#: DEV-75 — settings that are a share in %: only 0 to 100 is a value.
PERCENT_KEYS: frozenset[str] = frozenset({"billing_discount_bug", "billing_discount_request", "billing_discount_gift"})
PERCENT_OUT_OF_RANGE = "Hodnota je v percentách — musí byť od 0 do 100."
#: DEV-540 — the rounds of the agreement: at least one, at most ten (a round is a Poradca answer and a Staviteľ turn).
ROUNDS_KEYS: frozenset[str] = frozenset({"dohoda_kola"})
ROUNDS_RANGE = (1, 10)
ROUNDS_OUT_OF_RANGE = "Počet kôl dohody je celé číslo od 1 do 10."


# ── Process-local cache for typed getters ─────────────────────────────

_CACHE_TTL_SECONDS = 30.0
_cache: dict[str, tuple[str, str, float]] = {}
"""Map key → (value, value_type, expires_at_monotonic)."""


def invalidate_cache(key: Optional[str] = None) -> None:
    """Drop the cached value for *key* (or the whole cache if ``None``).

    Called from :func:`upsert` so a Settings-UI change takes effect on
    the next request rather than waiting up to ``_CACHE_TTL_SECONDS``.
    """
    if key is None:
        _cache.clear()
    else:
        _cache.pop(key, None)


def _load_effective(db: Session, key: str) -> tuple[str, str]:
    """Return ``(value_str, value_type)`` for *key* — DB row if present,
    default otherwise. Callers are expected to have validated the key
    exists in :data:`DEFAULT_SETTINGS`."""
    row = db.execute(select(SystemSetting).where(SystemSetting.key == key)).scalar_one_or_none()
    if row is not None:
        return row.value, row.value_type

    default = DEFAULT_SETTINGS.get(key)
    if default is None:
        raise KeyError(f"Unknown system setting: {key!r}")
    return default.value, default.value_type


def _cached(db: Session, key: str) -> tuple[str, str]:
    now = time.monotonic()
    cached = _cache.get(key)
    if cached is not None and cached[2] > now:
        return cached[0], cached[1]
    value, value_type = _load_effective(db, key)
    _cache[key] = (value, value_type, now + _CACHE_TTL_SECONDS)
    return value, value_type


def _parse_bool(value: str) -> bool:
    return value.strip().lower() in ("true", "1", "yes", "on")


def get_str(db: Session, key: str) -> str:
    """Return the effective string value of *key* (cached)."""
    value, _ = _cached(db, key)
    return value


def get_int(db: Session, key: str) -> int:
    """Return the effective integer value of *key* (cached)."""
    value, _ = _cached(db, key)
    return int(value)


def get_float(db: Session, key: str) -> float:
    """Return the effective float value of *key* (cached)."""
    value, _ = _cached(db, key)
    return float(value)


def get_bool(db: Session, key: str) -> bool:
    """Return the effective bool value of *key* (cached).

    Accepts the usual truthy strings ``true/1/yes/on`` (case-insensitive).
    """
    value, _ = _cached(db, key)
    return _parse_bool(value)


# ── Read (router-facing) ─────────────────────────────────────────────


def _category_of(default: _Default) -> SystemSettingCategoryRead:
    """DEV-1110 — the section the setting is drawn in, with its name and place on the page."""
    section = CATEGORIES[default.category]
    return SystemSettingCategoryRead(
        id=default.category,
        label=section.label,
        description=section.description,
        position=list(CATEGORIES).index(default.category),
    )


def _to_read_from_default(key: str, default: _Default) -> SystemSettingRead:
    return SystemSettingRead(
        key=key,
        value=default.value,
        label=default.label,
        unit=default.unit,
        value_type=default.value_type,
        description=default.description,
        category=_category_of(default),
        updated_at=None,
        updated_by=None,
        updated_by_username=None,
        is_default=True,
    )


def _to_read_from_row(row: SystemSetting, username: Optional[str] = None) -> SystemSettingRead:
    # label / unit / description / category are REGISTRY metadata — sourced from
    # DEFAULT_SETTINGS, never from the stored row, so a runtime override
    # still shows the current Slovak label/description/unit in its section rather
    # than a stale row.description. The row supplies only value + updated_* +
    # is_default=False. Unknown keys (admin-inserted, no default) fall
    # back to the raw key as label, the row's own description and no section.
    meta = DEFAULT_SETTINGS.get(row.key)
    return SystemSettingRead(
        key=row.key,
        value=row.value,
        label=meta.label if meta else row.key,
        unit=meta.unit if meta else "",
        value_type=row.value_type,
        description=meta.description if meta else row.description,
        category=_category_of(meta) if meta else None,
        updated_at=row.updated_at,
        updated_by=row.updated_by,
        updated_by_username=username,
        is_default=False,
    )


def _resolve_username(db: Session, user_id: Optional[UUID]) -> Optional[str]:
    """Return the ``username`` for a user id, or ``None`` if the user is
    missing (deleted or NULL on the row)."""
    if user_id is None:
        return None
    return db.execute(select(User.username).where(User.id == user_id)).scalar_one_or_none()


def registered() -> list[SystemSettingRead]:
    """Every registered setting at its default, ordered by key — what :func:`list_all` answers a fresh install.

    DEV-1110: the frontend guard draws the Settings page from exactly this (``backend.scripts.dump_system_settings``),
    so a setting the page would not draw in its section fails there the day it is registered."""
    return [_to_read_from_default(key, DEFAULT_SETTINGS[key]) for key in sorted(DEFAULT_SETTINGS)]


def list_all(db: Session) -> list[SystemSettingRead]:
    """Return every known setting.

    The result is the union of every key in :data:`DEFAULT_SETTINGS`
    plus any row in ``system_settings`` that does not correspond to a
    registered default (forward-compat for admin-inserted keys). DB
    rows override defaults; missing keys fall back to the default.

    Ordered by key ASC so the Settings page renders a stable list.
    """
    stored: dict[str, SystemSetting] = {row.key: row for row in db.execute(select(SystemSetting)).scalars()}
    keys = sorted(set(DEFAULT_SETTINGS.keys()) | set(stored.keys()))
    out: list[SystemSettingRead] = []
    for key in keys:
        row = stored.get(key)
        if row is not None:
            out.append(_to_read_from_row(row, _resolve_username(db, row.updated_by)))
            continue
        default = DEFAULT_SETTINGS.get(key)
        if default is not None:
            out.append(_to_read_from_default(key, default))
    return out


def get_by_key(db: Session, key: str) -> SystemSettingRead:
    """Return one setting by key — DB row if present, default otherwise.

    Raises :class:`ValueError` if the key is neither stored nor in
    :data:`DEFAULT_SETTINGS`.
    """
    row = db.execute(select(SystemSetting).where(SystemSetting.key == key)).scalar_one_or_none()
    if row is not None:
        return _to_read_from_row(row, _resolve_username(db, row.updated_by))

    default = DEFAULT_SETTINGS.get(key)
    if default is None:
        raise NotFoundError(f"Nastavenie {key!r} NEX Studio Visual nepozná.")
    return _to_read_from_default(key, default)


def _validate_value_for_type(value: str, value_type: SystemSettingValueType) -> None:
    """Raise :class:`ValueError` when *value* cannot be parsed as *value_type*."""
    if value_type == "string":
        return
    if value_type == "int":
        try:
            int(value)
        except ValueError as exc:
            raise ValueError(f"Hodnota {value!r} nie je celé číslo.") from exc
        return
    if value_type == "float":
        try:
            float(value)
        except ValueError as exc:
            raise ValueError(f"Hodnota {value!r} nie je číslo.") from exc
        return
    if value_type == "bool":
        if value.strip().lower() not in ("true", "false", "1", "0", "yes", "no", "on", "off"):
            raise ValueError(f"Hodnota {value!r} nie je áno/nie — použi true/false, 1/0, yes/no alebo on/off.")


#: Settings whose EMPTY value is a documented state rather than a mistake. Emptiness used to be
#: refused by a blanket ``min_length=1`` on the update schema, which made these states unreachable
#: from the very UI that manages them: ``template_init_script_path=""`` means "filesystem bootstrap
#: off" and ``reserved_port_ranges=""`` means "no ranges declared" (``reserved_ranges_status()``
#: reports ``configured=False`` for exactly that value). Every other key still refuses empty — an
#: empty ``github_org`` would break repository creation — but the rule now lives beside the meaning
#: instead of on the envelope that carries every setting alike.
EMPTY_MEANS_OFF: frozenset[str] = frozenset({"template_init_script_path", "reserved_port_ranges"})


def _validate_source_path_template(value: str) -> None:
    """Refuse a source-path template the engine cannot run from.

    The template decides where ``init.sh`` scaffolds a project, but the agent engine reads its charters
    from — and runs with its cwd at — a HARDCODED ``/opt/projects/<slug>``
    (``claude_agent.PROJECTS_ROOT``). Point this anywhere else and the two part company silently: the
    scaffold lands in the new location, charter provisioning finds no directory at the old one and
    SKIPS with an info log, the create answers 201, and the project only reveals itself as broken at
    the first dispatch — "Agent dispatch failed", with nothing on screen connecting it to a setting
    somebody changed weeks earlier. Editing a documented setting must not be able to produce that.
    """
    from backend.services.claude_agent import PROJECTS_ROOT

    rendered = Path(value.replace("{slug}", "__slug__"))
    if rendered.parent != PROJECTS_ROOT or "{slug}" not in value:
        raise ValueError(
            f"Umiestnenie zdrojového kódu musí byť priamo v {PROJECTS_ROOT}/ a obsahovať „{{slug}}“ "
            f"(napríklad „{PROJECTS_ROOT}/{{slug}}“). Motor tam hľadá pravidlá agentov a spúšťa ich "
            f"prácu — projekt založený inde by vznikol bez pravidiel."
        )


def upsert(
    db: Session,
    key: str,
    value: str,
    *,
    updated_by: Optional[UUID] = None,
) -> SystemSettingRead:
    """Create or update a setting row.

    Only keys registered in :data:`DEFAULT_SETTINGS` may be upserted —
    unknown keys are rejected so the Settings UI cannot drift from the
    backend's list of recognised settings. The row's ``description``
    and ``value_type`` are sourced from the default when creating;
    updates keep the stored description untouched.

    Raises :class:`ValueError` when ``key`` is unknown or when
    ``value`` cannot be parsed against the registered ``value_type``.
    """
    default = DEFAULT_SETTINGS.get(key)
    if default is None:
        raise NotFoundError(f"Nastavenie {key!r} NEX Studio Visual nepozná.")

    if value == "" and key not in EMPTY_MEANS_OFF:
        raise ValueError(f"Nastavenie {key!r} nesmie byť prázdne.")

    if key == "default_source_path_template":
        _validate_source_path_template(value)

    _validate_value_for_type(value, default.value_type)
    if key in PERCENT_KEYS and not 0 <= float(value) <= 100:
        raise ValueError(PERCENT_OUT_OF_RANGE)
    if key in ROUNDS_KEYS and not (value.strip().isdigit() and ROUNDS_RANGE[0] <= int(value) <= ROUNDS_RANGE[1]):
        raise ValueError(ROUNDS_OUT_OF_RANGE)

    row = db.execute(select(SystemSetting).where(SystemSetting.key == key)).scalar_one_or_none()

    if row is None:
        row = SystemSetting(
            key=key,
            value=value,
            value_type=default.value_type,
            description=default.description,
            updated_by=updated_by,
        )
        db.add(row)
    else:
        row.value = value
        # Keep value_type in sync with the registered default —
        # defensive against ``DEFAULT_SETTINGS`` evolution.
        row.value_type = default.value_type
        row.updated_by = updated_by

    db.flush()
    invalidate_cache(key)
    return _to_read_from_row(row, _resolve_username(db, row.updated_by))
