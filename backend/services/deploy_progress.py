"""Kde nasadenie práve je — aby človek rozoznal prácu od zamrznutia (ICCINT-153).

**Čo tomu predchádzalo.** 25.09.2026 pri prevzatí ostrého NEX Inboxu na MAGERi videl Director
niekoľko minút tú istú obrazovku a jediné slovo na tlačidle: ``Preberám…``. Jeho slová:

    „už niekoľko minút vidím tú istú obrazovku bez zmeny, bez informácie, že niečo sa deje.
     To treba napraviť, lebo mýli ma, neviem či skutočne niečo sa robí, alebo zamrzol systém."

Medzitým sa na server zákazníka prenášal zdrojový kód, stavali sa tri obrazy a reštartovali
kontajnery ostrej prevádzky. Ja som to vedel zistiť — spýtal som sa Dockera na cieli. Z obrazovky sa
to zistiť nedalo, a to je presne tá diera, ktorú má kokpit odstraňovať, nie vytvárať.

⚠️ **Druhá polovica toho problému: kto nevie, či sa niečo deje, klikne znovu.** Pri prevzatí ostrej
inštalácie zákazníka je to to posledné, čo chceme — preto sa tu drží aj to, že nasadenie BEŽÍ.

**Prečo v pamäti a nie v databáze.** Je to okamžitý stav bežiacej práce, nie záznam — po reštarte
kokpitu už žiadne nasadenie nebeží, takže prázdna pamäť je správna odpoveď. Rovnaký predpoklad ako
pri :mod:`backend.services.pipeline_ws`: NEX Studio beží v jednom procese.

**DEV-644 — každý krok má svoj čas a stavba hovorí, kde je.** 06.12.2026 stála na stránke PROD Orthodox Hermenia
13 aj 32 minút tá istá veta, kým stavbu po 45 minútach nezastavil strop. Director: „Nasadenie aplikácie na UAT alebo
PROD trvá dosť dlho, a za ten čas veľa z toho neukazuje obrazovka. Určite môžeme nejako odhadnúť objem práce a
zobraziť prehľadne s indikátorom?“ Hotový krok si preto pamätá, koľko trval (nasadenie ho na konci zapíše k svojmu
záznamu — z toho kokpit odhaduje ďalšie), stavba obrazov číta svoj výstup priebežne a strop kokpitu je vidieť.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional

from backend.core.test_seam import for_tests

#: Kroky, ktoré nasadenie naozaj robí — v poradí, v akom prebiehajú. Text je pre človeka na obrazovke.
KROK_PRIPRAVA = "pripravujem predpis a nastavenia"
#: DEV-68: the build runs while the installation is untouched; the outage starts only with the next step.
KROK_STAVBA = "prenášam zdrojový kód a staviam obrazy — bežiaca inštalácia sa zatiaľ nemení"
#: DEV-116: the database is backed up after the build, before anything is replaced.
KROK_ZALOHA = "zálohujem databázu — bežiaca inštalácia sa zatiaľ nemení"
KROK_SPUSTENIE = "spúšťam novú verziu — aplikácia je teraz chvíľu nedostupná"
KROK_MIGRACIA = "migrujem databázu"
KROK_OVERENIE = "overujem, že aplikácia odpovedá"
KROK_UPRATOVANIE = "upratujem po sebe"
#: DEV-291 — len po zlyhanom ostrom nasadení, keď databáza ostala v pôvodnom stave.
KROK_NAVRAT = "nová verzia zlyhala — vraciam predošlú verziu"


@dataclass(frozen=True)
class Step:
    """DEV-644 — a step under a stable key (what the deploy's record keeps) and the sentence the screen says."""

    key: str
    text: str


#: Every step in the order a deploy goes through them.
STEPS: tuple[Step, ...] = (
    Step("priprava", KROK_PRIPRAVA),
    Step("stavba", KROK_STAVBA),
    Step("zaloha", KROK_ZALOHA),
    Step("spustenie", KROK_SPUSTENIE),
    Step("migracia", KROK_MIGRACIA),
    Step("overenie", KROK_OVERENIE),
    Step("upratovanie", KROK_UPRATOVANIE),
    Step("navrat", KROK_NAVRAT),
)
_KEY_OF_TEXT = {s.text: s.key for s in STEPS}
TEXT_OF_KEY = {s.key: s.text for s in STEPS}


def key_of(text: str) -> str:
    """The key of a step's sentence."""
    return _KEY_OF_TEXT[text]


def planned(environment: str, elsewhere: bool) -> list[str]:
    """The steps a deploy goes through when nothing fails: the backup only on PROD, the cleanup only on another machine
    (``orchestrator._uprac_na_cieli``), the way back never — it happens only after a failure."""
    return [
        s.key
        for s in STEPS
        if s.key != "navrat" and (s.key != "zaloha" or environment == "prod") and (s.key != "upratovanie" or elsewhere)
    ]


@dataclass(frozen=True)
class BuildProgress:
    """DEV-644 — where the build of the images is, read from its output as it comes (BuildKit's plain progress)."""

    images_done: int
    images_total: int
    steps_done: int
    steps_total: int


#: ``#12 [backend 3/9] RUN pip install …`` — a step of a Dockerfile starts (the name may carry the stage: ``frontend
#: build``).
_STEP_LINE = re.compile(r"^#(\d+) \[(.+?) (\d+)/(\d+)\]")
#: ``#12 DONE 450.3s`` / ``#12 CACHED`` — that step is finished.
_FINISHED_LINE = re.compile(r"^#(\d+) (?:DONE\b|CACHED\b)")
#: ``#25 naming to docker.io/library/x-backend:v2.1.0 done`` — an image is ready.
_IMAGE_LINE = re.compile(r"^#\d+ naming to \S+ done")


@dataclass
class _BuildReader:
    """Reads the build's output line by line; keeps only counts — never the output itself."""

    images_total: int = 0
    images_done: int = 0
    steps: dict[str, tuple[str, int]] = field(default_factory=dict)  # vertex → (stage name, its step count)
    finished: set[str] = field(default_factory=set)

    def read(self, line: str) -> None:
        line = line.strip()
        started = _STEP_LINE.match(line)
        if started:
            self.steps.setdefault(started.group(1), (started.group(2), int(started.group(4))))
            return
        done = _FINISHED_LINE.match(line)
        if done:
            self.finished.add(done.group(1))
            return
        if _IMAGE_LINE.match(line):
            self.images_done += 1

    def progress(self) -> BuildProgress:
        totals: dict[str, int] = {}
        for name, count in self.steps.values():
            totals[name] = max(totals.get(name, 0), count)
        return BuildProgress(
            images_done=min(self.images_done, self.images_total) if self.images_total else self.images_done,
            images_total=self.images_total,
            steps_done=sum(1 for vertex in self.steps if vertex in self.finished),
            steps_total=sum(totals.values()),
        )


@dataclass(frozen=True)
class Priebeh:
    """Čo sa práve deje s jednou inštaláciou."""

    krok: str
    #: Kedy sa začalo CELÉ nasadenie — z toho sa počíta, ako dlho už beží.
    zacate: float
    #: Kedy sa začal TENTO krok. Dlho visiaci krok je iná informácia než dlho bežiace nasadenie.
    krok_od: float
    #: DEV-644 — the steps already finished, in order: ``(key, seconds)``.
    hotove: tuple[tuple[str, int], ...] = ()
    #: DEV-644 — where the build of the images is, while it runs.
    stavba: Optional[BuildProgress] = None
    #: DEV-644 — when the cockpit's limit stops the deploy (``time.time()``), once the limit runs.
    zastavi_o: Optional[float] = None
    #: DEV-644 — when the deploy ended (set by :func:`skonci` on the record it returns).
    skoncene: Optional[float] = None
    #: DEV-644 — how many images the build made, once it started.
    obrazov: Optional[int] = None

    def trva_sekund(self, teraz: Optional[float] = None) -> int:
        return max(0, int((teraz if teraz is not None else time.time()) - self.zacate))

    def krok_trva_sekund(self, teraz: Optional[float] = None) -> int:
        return max(0, int((teraz if teraz is not None else time.time()) - self.krok_od))

    @property
    def kluc(self) -> str:
        """The key of the step running now."""
        return key_of(self.krok)

    def zaznam(self) -> list[dict[str, object]]:
        """What the deploy's record keeps: every finished step and how long it took."""
        return [{"key": key, "seconds": seconds} for key, seconds in self.hotove]


_zamok = threading.Lock()
_bezi: dict[str, Priebeh] = {}
_citace: dict[str, _BuildReader] = {}


def _kluc(instance_dir: Path) -> str:
    """Priečinok inštalácie. Obe strany si ho vedia spočítať rovnako — obrazovka aj nasadenie."""
    return str(instance_dir)


def zacni(instance_dir: Path, krok: str = KROK_PRIPRAVA) -> None:
    """Nasadenie sa začalo. Opakované volanie čas začiatku NEPREPÍŠE — inak by sa „beží 8 minút"
    pri každom kroku vynulovalo a dlhé nasadenie by navonok vyzeralo ako stále čerstvé."""
    teraz = time.time()
    with _zamok:
        predosle = _bezi.get(_kluc(instance_dir))
        if predosle is None:
            _bezi[_kluc(instance_dir)] = Priebeh(krok=krok, zacate=teraz, krok_od=teraz)
        else:
            _bezi[_kluc(instance_dir)] = _next_step(predosle, krok, teraz)


def _next_step(predosle: Priebeh, krok: str, teraz: float) -> Priebeh:
    """The record moved to *krok*: the step it leaves is kept with its time; the build's counts belong to the build."""
    if krok == predosle.krok:
        return predosle
    hotove = predosle.hotove + ((predosle.kluc, predosle.krok_trva_sekund(teraz)),)
    return replace(predosle, krok=krok, krok_od=teraz, hotove=hotove, stavba=None)


def krok(instance_dir: Path, krok: str) -> None:
    """Posuň na ďalší krok. Keď nasadenie nebeží, nezačína ho — hlásiť priebeh práce, ktorá nebeží,
    by bola nepravda."""
    teraz = time.time()
    with _zamok:
        predosle = _bezi.get(_kluc(instance_dir))
        if predosle is None:
            return
        _bezi[_kluc(instance_dir)] = _next_step(predosle, krok, teraz)
        _citace.pop(_kluc(instance_dir), None)


def strop(instance_dir: Path, sekund: float) -> None:
    """DEV-644 — the cockpit's limit starts: the deploy is stopped *sekund* from now. The screen says when."""
    with _zamok:
        predosle = _bezi.get(_kluc(instance_dir))
        if predosle is not None:
            _bezi[_kluc(instance_dir)] = replace(predosle, zastavi_o=time.time() + sekund)


def stavba_obrazov(instance_dir: Path, obrazov: int) -> None:
    """DEV-644 — the build starts and will make *obrazov* images; its output is read from now on."""
    with _zamok:
        predosle = _bezi.get(_kluc(instance_dir))
        if predosle is None:
            return
        reader = _BuildReader(images_total=obrazov)
        _citace[_kluc(instance_dir)] = reader
        _bezi[_kluc(instance_dir)] = replace(predosle, stavba=reader.progress(), obrazov=obrazov)


def riadok_stavby(instance_dir: Path, riadok: str) -> None:
    """DEV-644 — one line of the build's output: the counts move, the line itself is not kept."""
    with _zamok:
        reader = _citace.get(_kluc(instance_dir))
        predosle = _bezi.get(_kluc(instance_dir))
        if reader is None or predosle is None:
            return
        reader.read(riadok)
        _bezi[_kluc(instance_dir)] = replace(predosle, stavba=reader.progress())


def skonci(instance_dir: Path) -> Optional[Priebeh]:
    """Nasadenie skončilo — úspechom aj neúspechom. ⚠️ Musí sa zavolať v OBOCH prípadoch: záznam,
    ktorý zostane visieť, by navždy tvrdil, že sa pracuje, a ďalšie nasadenie by sa nedalo spustiť.

    DEV-644 — returns the whole run with its last step closed (``None`` when nothing ran), for the deploy's record."""
    teraz = time.time()
    with _zamok:
        _citace.pop(_kluc(instance_dir), None)
        posledne = _bezi.pop(_kluc(instance_dir), None)
    if posledne is None:
        return None
    hotove = posledne.hotove + ((posledne.kluc, posledne.krok_trva_sekund(teraz)),)
    return replace(posledne, hotove=hotove, stavba=None, skoncene=teraz)


def stav(instance_dir: Path) -> Optional[Priebeh]:
    """Čo sa s touto inštaláciou deje, alebo ``None``, keď nič."""
    with _zamok:
        return _bezi.get(_kluc(instance_dir))


def bezi(instance_dir: Path) -> bool:
    """Beží pre túto inštaláciu nasadenie? Podľa toho sa druhé spustenie odmietne."""
    return stav(instance_dir) is not None


def runs_for_project(project_slug: str) -> bool:
    """DEV-703 — is an installation of the project being deployed? An installation's folder ends with the project's
    slug (``uat_provisioner.instance_dir_for``); a project is not archived while one is."""
    tail = "/" + project_slug
    with _zamok:
        return any(key.rstrip("/").endswith(tail) for key in _bezi)


def kolko_bezi() -> int:
    """Koľko nasadení práve beží — reštart kokpitu by ich prerušil (DEV-193, ``/health/busy``)."""
    with _zamok:
        return len(_bezi)


@for_tests
def _vycisti_vsetko() -> None:
    """Len pre skúšky — pamäť je procesová a medzi skúškami by sa prenášala."""
    with _zamok:
        _bezi.clear()
        _citace.clear()
