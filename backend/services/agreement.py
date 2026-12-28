"""DEV-540 — the Staviteľ and Poradca settle the Staviteľ's questions, the Špecifikácia and the plan between themselves.

Director 28.11.2026: „Ak vzniknú otázky Staviteľa zadá ich priamo Poradcovi. Poradca odpovie avšak Staviteľ neprijíma
ich slepo ale vyhodnotí. Ak Staviteľ s tým súhlasí zapracuje návrh Poradcu … Ak sa staviteľovi niečo nezdá alebo
nesúhlasí vráti to Poradcovi na premyslenie. Takto to môže pokračovať 5 krát … Ak po 5 pokusov Staviteľ a Poradca
nevedeli odstrániť problém až potom kokpit sa obráti na mňa na definitívne rozhodnutie. Taký istý postup bude aj pri:
Schválení špecifikácie, Schválení plánu, Pri otázkach programátora.“ On the proposal: „…súhlasím … s tým upresnením, že
v riadiacom centre by som chcel vidieť obsah ich rozhovoru.“

**When.** After every turn of the Staviteľ (``pipeline_runner``) the cockpit looks at where the build stopped, for an
account that has the agreement (``users.agreement``; learners decide one by one):

- on cards (``decision_needed``) — Poradca assesses every card; the ones only the Manažér may decide (scope beyond the
  brief, the customer's business rules, money, deleting data, access) and the ones tied to them wait for him, the
  others are decided with Poradca's proposal — the Staviteľ weighs it and puts a card again with his ``objection``
  when he does not agree;
- on a question (``agent_question``, in every phase) — Poradca answers; the Staviteľ asks again with „NÁMIETKA:“
  when he does not agree;
- on the Špecifikácia at the end of Príprava and on the plan at the end of Návrh — Poradca agrees (the phase is
  approved, the Manažér gets a word about it and may return it „Späť do Prípravy“) or names what to fix (it goes back
  to the Staviteľ, who works in what he agrees with and says why not the rest).

Vizuál stays the Manažér's. Each round is a row (:class:`Agreement`); after the rounds of the setting
``dohoda_kola`` without agreement, or when Poradca cannot answer, the Manažér decides — with both positions on screen.
Poradca's answers stand in Riadiace centrum as build messages of their own.

**Verifikácia (DEV-570).** Director 30.11.2026: „Chcel by som pridať automatické spúšťanie overena, s tými istými
podmienkami ako ostatné do 5 pokusov, mňa kontaktovať len vtedy, ak ani piatý krát sa nepodarí opraviť nález
auditora“ — „Súhlasím“. Once Programovanie ends and its CI is green, the cockpit steps to Verifikácia itself
(:func:`step_to_verification`); a card of Verifikácia Poradca decides starts the fix (DEV-552), and the cards the
agreement decided in a row are the rounds of ``dohoda_kola`` (:func:`fixes_in_a_row`) — the card after the last of
them is the Manažér's. „Schváliť na Hotovo“ stays his.

Never raises into the build: every trouble is a sentence on the row and the decision stays with the Manažér.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import agreement as rows
from backend.db.models.agreement import Agreement
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineMessage, PipelineState
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.services import system_setting

logger = logging.getLogger(__name__)

#: What the decide/answer/approval payload carries when the agreement applies Poradca's answer.
VIA = "agreement"
ROUNDS_KEY = "dohoda_kola"
#: DEV-548 — what only the Manažér decides: a fixed list, and Poradca names the topic first (``manažér: peniaze — …``).
#: Director 29.11.2026: „Staviteľ každú otázku konzuľtuje s poradcom.“ A change of the database structure is no topic of
#: his here — it has its own approval (Ri); nor is a change of behaviour within the version's brief.
MANAZER_CATEGORIES = {
    "rozsah": "Rozsah",
    "pravidla": "Pravidlá zákazníka",
    "peniaze": "Peniaze",
    "mazanie": "Mazanie údajov",
    "pristupy": "Prístupy",
}
#: How the Staviteľ starts a question he asks again because he does not agree with Poradca's answer.
QUESTION_OBJECTION = "NÁMIETKA:"

NOT_A_PERSON = "Rozhodnutie dohodou zapisuje len NEX Studio Visual samo — z obrazovky sa takto rozhodnúť nedá."
DECIDED_SUFFIX = " — návrh Poradcu v dohode so Staviteľom"
CARDS_DIRECTIVE_HEAD = (
    "Poradca v dohode s tebou navrhol tieto rozhodnutia konzultácie. Neprijímaj ich slepo — posúď každé: keď "
    "súhlasíš, zapracuj ho; keď nesúhlasíš, polož kartu znova ako konzultáciu a do jej `objection` napíš, prečo "
    "nesúhlasíš — Poradca ju posúdi znova:\n"
)
QUESTION_ANSWER_TAIL = (
    "\n\nPosúď túto odpoveď Poradcu, neprijímaj ju slepo. Keď s ňou nesúhlasíš, opýtaj sa znova a otázku začni "
    "slovom „NÁMIETKA:“ s dôvodom — Poradca ju posúdi znova."
)
RETURN_HEAD = (
    "Poradca v dohode s tebou posúdil {what} a našiel, čo treba opraviť (kolo {round} z {rounds}). Neprijímaj to "
    "slepo — posúď každý bod: s čím súhlasíš, zapracuj; s čím nesúhlasíš, napíš v odpovedi prečo. Potom fázu znova "
    "uzavri; Poradca ju posúdi znova.\n\n{findings}"
)
APPROVED = "{what} schválená dohodou Staviteľa a Poradcu (kolo {round} z {rounds})."
APPROVED_NOTICE = (
    "Staviteľ a Poradca sa dohodli: {what} je schválená (kolo {round} z {rounds}). Ich rozhovor je vyššie; keď s "
    "niečím nesúhlasíš, vráť stavbu „Späť do Prípravy“."
)
ESCALATED = (
    "Staviteľ a Poradca sa nedohodli ani po {rounds} kolách — rozhodni ty. Pozícia Staviteľa aj návrh Poradcu sú "
    "vyššie v rozhovore."
)
#: DEV-570 — the cards of Verifikácia: the ones the agreement decides in a row are the rounds of the fixes.
FIX_SOURCES = ("verifikacia_fix", "verifikacia_fail")
FIX_ESCALATED = (
    "Ani {rounds}. oprava, na ktorej sa Staviteľ a Poradca dohodli, neodstránila nález Auditora — rozhodni ty, ako "
    "ďalej. Nálezy Auditora aj doterajšie opravy sú vyššie v rozhovore; keď kartu rozhodneš ty, opravy sa počítajú "
    "odznova."
)
#: DEV-570 — the cockpit's own step to Verifikácia is said as the cockpit's: neither Poradca nor the Manažér took it.
BY_COCKPIT = "cockpit"
STEP = (
    "Kontroly na GitHube prešli a NEX Studio Visual spúšťa overenie samo — Staviteľ a Poradca pracujú v dohode. Keď "
    "Auditor nájde chybu, opravia ju v dohode; na teba sa NEX Studio Visual obráti, až keď nález neodstráni ani "
    "{rounds}. oprava."
)
STEP_AFTER_FIX = (
    "Kontroly na GitHube po {fix}. oprave z {rounds} prešli a NEX Studio Visual spúšťa overenie samo. Keď nález "
    "Auditora neodstráni ani {rounds}. oprava, rozhodneš ty."
)
STEP_REFUSED = "Overenie sa nedalo spustiť samo ({why}) — stlač {button}."
#: DEV-939 — a red CI after Programovanie goes back to the Staviteľ by itself, as the Auditor's finding does.
CI_FIX = (
    "Kontroly na GitHube po Programovaní zlyhali — NEX Studio Visual vrátilo prácu Staviteľovi na opravu samo "
    "({fix}. oprava z {rounds}). Na teba sa obráti, až keď kontroly neprejdú ani po {rounds}. oprave."
)
CI_FIX_EXHAUSTED = "Kontroly na GitHube neprešli ani po {rounds}. oprave v dohode — rozhodni ty: {button}."
CI_FIX_REFUSED = "Prácu sa nepodarilo vrátiť Staviteľovi samo ({why}) — stlač {button}."
MANAZER_ONLY = "Toto rozhoduje len Manažér: {why}"
CARDS_FOR_MANAZER = "Karty, ktoré rozhoduje Manažér: {list}. Ostatné rozhodol Poradca v dohode so Staviteľom."
NOT_ASSESSED = "Poradca kartu neposúdil"
#: DEV-775 — names the card the Manažér decides that this one is tied to.
TIED = "súvisí s kartou {card}, ktorú rozhoduje Manažér"
NOT_READY = "Poradca teraz nevie bežať ({why}) — rozhodni sám ako doteraz."
BUSY = "Poradca práve odpovedá v rozhovore tejto fázy — rozhodni sám, alebo počkaj."
NO_ANSWER = "Poradca nedokončil odpoveď — rozhodni sám ako doteraz."
NO_VERDICT = "Poradca nepovedal, či súhlasí (blok <dohoda>) — rozhodni sám ako doteraz."
MOVED_ON = "Kým Poradca odpovedal, stavba sa pohla ďalej — jeho odpoveď sa nepoužila."
NOT_APPLIED = "Odpoveď Poradcu sa nedala použiť ({why}) — rozhodni sám ako doteraz."
POSITION_ROUND = "Poradca v dohode so Staviteľom (kolo {round} z {rounds}):\n\n{answer}"

#: What Poradca must leave to the Manažér — the same words in every question (DEV-548: the fixed list, topic first).
MANAZER_TOPICS = (
    "len tieto témy — napíš najprv tému, potom pomlčku a dôvod: rozsah (rozšírenie rozsahu za zadanie verzie), "
    "pravidla (obchodné pravidlá zákazníka, ktoré Špecifikácia nemá), peniaze, mazanie (mazanie údajov zákazníka), "
    "pristupy (prístupy a bezpečnosť); zmenu štruktúry databázy posúď sám (DEV-701) — Manažérovi patrí, len keď "
    "zahodí existujúce údaje zákazníka (téma mazanie); zmena správania v rámci zadania verzie ani technická voľba "
    "tiež nie — tie rozhodni sám"
)
#: DEV-548 — Poradca proposes to hold a card of Verifikácia: holding is waiting for a person, so the card is his.
HOLD = "podržanie karty, ako navrhuje Poradca — rozhodni, kedy a ako pokračovať"
WITHOUT_TOPIC = (
    "Poradca otázku nechal na Manažéra bez témy z pevného zoznamu ({why}) — rozhodni sám; pri ďalšej otázke ju "
    "rozhodne Poradca."
)

CARDS_HEAD = (
    "Dohoda so Staviteľom (kolo {round} z {rounds}): Staviteľ sa zastavil na kartách rozhodnutí ({count}). Posúď "
    "každú tak dôkladne, ako keby ťa Manažér požiadal overiť len ju — pred posudkom si over, čo treba (Špecifikácia, "
    "kód, dokumenty). Tvoj návrh dostane Staviteľ a sám ho vyhodnotí; keď nesúhlasí, položí kartu znova s námietkou "
    "a posúdiš ju znova.\n\n"
    "Ku každej karte napíš práve jeden blok v tomto tvare (bez ďalšieho textu vnútri):\n\n"
    '<posudok karta="N">\n'
    "voľba: presný text jednej z možností karty — alebo „Vlastné rozhodnutie: …“, keď nevyhovuje žiadna\n"
    "prečo: jedna veta\n"
    "pokyn: čo má Staviteľ pri tejto voľbe ešte zapracovať — len to, čo plánu v karte chýba; „—“, keď nič\n"
    "manažér: len keď kartu smie rozhodnúť iba Manažér ({topics}) — jedna veta prečo; inak tento riadok vynechaj\n"
    "</posudok>\n\nKarty:"
)
QUESTION_HEAD = (
    "Dohoda so Staviteľom (kolo {round} z {rounds}): Staviteľ sa počas práce pýta. Odpovedz mu priamo a s dôkazom "
    "(časť Špecifikácie, súbor, Znalostná báza) — over si, čo treba. Staviteľ tvoju odpoveď vyhodnotí; keď nesúhlasí, "
    "opýta sa znova s „NÁMIETKA:“. Keď otázku smie rozhodnúť iba Manažér ({topics}), napíš len "
    "<manazer>jedna veta prečo</manazer>.\n\nOtázka Staviteľa:\n{question}"
)
#: DEV-701 — the Staviteľ stopped on a change of the database structure in Programovanie; Poradca approves it.
SCHEMA_HEAD = (
    "Dohoda so Staviteľom (kolo {round} z {rounds}): Staviteľ zastavil, lebo úloha mení štruktúru databázy. Posúď "
    "zmenu proti dokumentu štruktúry databázy tejto verzie a schválenej štruktúre v Znalostnej báze — či je správna, "
    "úplná a či zachová údaje zákazníka; over si, čo treba. Na koniec napíš práve jeden blok: <dohoda>súhlas</dohoda>, "
    "keď ju možno schváliť (NEX Studio Visual ju zapíše do Znalostnej bázy a Staviteľ pokračuje), alebo "
    "<dohoda>nesúhlas</dohoda> a nad ním očíslované body — čo opraviť a prečo. Keď zmena zahodí existujúce údaje "
    "zákazníka, napíš <manazer>mazanie — jedna veta prečo</manazer>; o ostatnom rozhodni sám ({topics}).\n\n"
    "Čo Staviteľ mení:\n{change}"
)
#: DEV-701 — what the Staviteľ hears when Poradca does not approve the database change.
SCHEMA_RETURN = (
    "{head}\n\nZmenu štruktúry databázy Poradca neschválil — uprav dokument štruktúry databázy podľa jeho bodov a "
    "zastav sa znova so zmenou na schválenie."
)
APPROVAL_HEAD = (
    "Dohoda so Staviteľom (kolo {round} z {rounds}): Staviteľ uzavrel {phase} a {what} čaká na schválenie. Posúď ju "
    "ako pred schválením (charta, časť 6) — proti zadaniu verzie, cieľom používateľov a pravidlám ICC; over si, čo "
    "treba. Na koniec napíš práve jeden blok: <dohoda>súhlas</dohoda>, keď je pripravená, alebo "
    "<dohoda>nesúhlas</dohoda> a nad ním očíslované body — čo opraviť a prečo. Keď o niečom smie rozhodnúť iba "
    "Manažér ({topics}), napíš <manazer>jedna veta prečo</manazer>."
)
APPROVAL_REPLY = "\n\nČo Staviteľ odpovedal na tvoje body z predošlého kola:\n{reply}"
#: DEV-554 — what the Manažér reads of Poradca's answer in the dialog. The Director 29.11.2026: „text, ktorý je
#: vypísaný do komunikacie je plne pokynov čísliel a pojmov, ani ja z toho skoro nič nerozumiem. Text má byť výstižný
#: ludsky.“
HUMAN_BLOCK = "pre-manazera"
HUMAN_HINT = (
    "\n\nNa začiatok odpovede napíš blok <pre-manazera>jedna až dve vety pre Manažéra: čo navrhuješ a prečo — ľudsky, "
    "slovami jeho práce, bez ciest k súborom, kódu, čísiel riadkov, mien z kódu a skratiek</pre-manazera>. Až za ním "
    "napíš Staviteľovi všetko, čo potrebuje."
)
#: DEV-549 — a fault of the cockpit, not of the application: Poradca says so and the cockpit files the ticket.
COCKPIT_FAULT_HINT = (
    "\n\nKeď je príčinou chyba NEX Studio Visual (vývojového prostredia), nie aplikácie — kontrola NEX Studio Visual "
    "hlási chybu, ktorá v aplikácii nie je, nástroj NEX Studio Visual zlyhá, karta radí opravovať aplikáciu, hoci je v "
    "poriadku —, vysvetli to Staviteľovi a namiesto posudku pridaj blok <tiket-nsv>názov chyby na prvom riadku; pod "
    "ním čo NEX Studio Visual robí zle, kde a čím je to dokázané</tiket-nsv>. NEX Studio Visual založí tiket nášmu "
    "technickému tímu a vývoj sa pozastaví, kým neodpovie — najprv oprava, potom pokračujeme. Chybu aplikácie takto "
    "neoznačuj; tú opraví Staviteľ."
)
#: DEV-571 — the question stands on ANOTHER project of the cockpit: Poradca prepares its ticket, the Manažér founds it
#: with one click and the build waits until that project's version with the ticket is done.
OTHER_PROJECT_HINT = (
    "\n\nKeď Staviteľ stojí na tom, že iný projekt NEX Studio Visual musí niečo doplniť — popis rozhrania, koncový "
    "bod, údaj, ktorý jeho dokumentácia nemá — a zadanie nedovoľuje to obísť ani odhadnúť, vysvetli to Staviteľovi a "
    "pridaj blok "
    '<tiket-projektu projekt="slug toho projektu" druh="poziadavka" cesta="verzia">názov na prvom riadku; pod ním '
    "presne, čo má ten projekt doplniť, a podľa čoho sa pozná hotové</tiket-projektu> (cesta „rychla-oprava“, keď ide "
    "len o doplnenie dokumentácie). Slug je meno priečinka v /opt/project-docs. Manažér tiket založí jedným klikom a "
    "stavba počká, kým bude verzia toho projektu s tiketom hotová; potom pokračuje sama. Takto označ len prácu v inom "
    "projekte, nie v tomto."
)

#: What the Špecifikácia and the plan are called in the sentences.
WHAT = {rows.KIND_SPEC: "Špecifikácia", rows.KIND_PLAN: "Návrh (plán stavby)"}
WHAT_ACCUSATIVE = {rows.KIND_SPEC: "Špecifikáciu", rows.KIND_PLAN: "Návrh (plán stavby)"}
PHASE = {rows.KIND_SPEC: "Prípravu", rows.KIND_PLAN: "Návrh"}
APPROVE_ACTION = {rows.KIND_SPEC: "approve_spec", rows.KIND_PLAN: "schvalit"}

_POSUDOK = re.compile(r'<posudok\s+karta="(\d{1,3})"\s*>(.*?)</posudok>', re.S)
#: A line that starts a field of the block; the lines after it, up to the next field, carry on its value.
_FIELD = re.compile(r"^\s*(voľba|volba|prečo|preco|pokyn(?:\s+pre\s+staviteľa)?|manažér|manazer)\s*:\s*(.*)$", re.I)
_NO_VALUE = {"", "-", "—", "–", "nič", "žiadny", "netreba", "pokyn netreba", "nie"}
_MANAZER = re.compile(r"<manazer>(.*?)</manazer>", re.S | re.I)
_DOHODA = re.compile(r"<dohoda>\s*(s[uú]hlas|nes[uú]hlas)\s*</dohoda>", re.I)
_BLOCKS = re.compile(r"<(manazer|dohoda|tiket-nsv|tiket-projektu|pre-manazera)\b[^>]*>.*?</\1>", re.S | re.I)
_HUMAN = re.compile(r"<pre-manazera>(.*?)</pre-manazera>", re.S | re.I)
#: How the Manažér's own decision starts on a card (``pipeline_status.OWN_DECISION_LABEL``).
OWN_DECISION = "Vlastné rozhodnutie"


@dataclass(frozen=True)
class Assessment:
    """Poradca's word on one card."""

    choice: str
    why: str
    instruction: Optional[str] = None
    #: Why only the Manažér may decide the card — ``None`` when Poradca decides it.
    manazer: Optional[str] = None
    #: DEV-548 — the topic of the fixed list it falls under (``MANAZER_CATEGORIES``).
    category: Optional[str] = None


@dataclass(frozen=True)
class Subject:
    """What the Staviteľ stopped on — a new stop is a new message, so a new subject."""

    kind: str
    seq: int
    #: The Staviteľ does not agree with Poradca's last answer — the round goes on.
    objection: bool = False
    consultation: Optional[dict[str, Any]] = None
    #: The question, or what the Staviteľ said when he closed the phase.
    text: str = ""
    stage: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


# ── who has it, how many rounds ──────────────────────────────────────────────────────────────────────────────────────


def owner_of(db: Session, version_id: uuid.UUID) -> Optional[User]:
    """The account that leads the version's project — its switch decides (as its agent settings do)."""
    return db.execute(
        select(User)
        .join(Project, Project.created_by == User.id)
        .join(Version, Version.project_id == Project.id)
        .where(Version.id == version_id)
    ).scalar_one_or_none()


def wanted(db: Session, version_id: uuid.UUID) -> bool:
    owner = owner_of(db, version_id)
    return bool(owner is not None and owner.agreement)


def max_rounds(db: Session) -> int:
    return system_setting.get_int(db, ROUNDS_KEY)


# ── the fixes after Verifikácia (DEV-570) ────────────────────────────────────────────────────────────────────────────


def is_fix_card(subject: Subject) -> bool:
    """A card of Verifikácia — the Auditor found a blocker; deciding it starts a fix."""
    return subject.kind == rows.KIND_CARDS and (subject.consultation or {}).get("source") in FIX_SOURCES


def fixes_in_a_row(db: Session, version_id: uuid.UUID, before_seq: Optional[int] = None) -> int:
    """DEV-570 — how many cards of Verifikácia before ``before_seq`` (all, when ``None``) the agreement decided in a
    row, counted back from the latest: each started a fix, so they are the rounds of the fixes. A card the Manažér
    decided himself ends the row — his decision starts the count anew."""
    from backend.services import orchestrator

    query = select(PipelineMessage.seq).where(
        PipelineMessage.version_id == version_id,
        orchestrator._carries_decision_queue(),
        PipelineMessage.payload["consultation"]["source"].astext.in_(FIX_SOURCES),
        PipelineMessage.seq > orchestrator.back_to_priprava_seq(db, version_id),
    )
    if before_seq is not None:
        query = query.where(PipelineMessage.seq < before_seq)
    cards = list(db.execute(query.order_by(PipelineMessage.seq.desc())).scalars())
    if not cards:
        return 0
    decided = dict(
        db.execute(
            select(Agreement.subject_seq, Agreement.outcome).where(
                Agreement.version_id == version_id,
                Agreement.kind == rows.KIND_CARDS,
                Agreement.subject_seq.in_(cards),
            )
        ).all()
    )
    count = 0
    for seq in cards:
        if decided.get(seq) != rows.AGREED:
            break
        count += 1
    return count


# ── reading Poradca's answer ─────────────────────────────────────────────────────────────────────────────────────────


def _fields(body: str) -> dict[str, str]:
    found: dict[str, list[str]] = {}
    current: Optional[str] = None
    for line in body.splitlines():
        started = _FIELD.match(line)
        if started:
            name = started.group(1).casefold().replace("ľ", "l").replace("č", "c").replace("ž", "z").replace("é", "e")
            current = name.split()[0]
            found.setdefault(current, []).append(started.group(2))
        elif current is not None:
            found[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in found.items()}


def _value(text: str) -> Optional[str]:
    return None if text.casefold().strip(" .") in _NO_VALUE else text


def manazer_reason(text: str) -> Optional[tuple[str, str]]:
    """DEV-548 — ``(topic, the sentence for the Manažér)`` when *text* starts with a topic of the fixed list
    (``peniaze — mení sa cena`` → ``("peniaze", "Peniaze — mení sa cena")``); ``None`` for anything else — such a card
    or question is not the Manažér's."""
    words = re.split(r"\s*[—–:-]\s*|\s+", (text or "").strip(), maxsplit=1)
    key = words[0].casefold().translate(str.maketrans("áäčďéíľĺňóôŕšťúýž", "aacdeillnoorstuyz")) if words else ""
    if key not in MANAZER_CATEGORIES:
        return None
    rest = words[1].strip() if len(words) > 1 else ""
    return key, MANAZER_CATEGORIES[key] + (f" — {rest}" if rest else "")


def parse_cards(content: str) -> dict[int, Assessment]:
    """The ``<posudok>`` blocks of an answer, by card number; a block without a choice and without a word for the
    Manažér is no assessment. DEV-548: the word for the Manažér counts only with a topic of the fixed list."""
    found: dict[int, Assessment] = {}
    for number, body in _POSUDOK.findall(content or ""):
        fields = _fields(body)
        choice = fields.get("volba", "").strip().strip('„“"')
        reason = manazer_reason(_value(fields.get("manazer", "").strip()) or "")
        if not choice and not reason:
            continue
        found.setdefault(
            int(number),
            Assessment(
                choice=choice,
                why=fields.get("preco", ""),
                instruction=_value(fields.get("pokyn", "").strip()),
                manazer=reason[1] if reason else None,
                category=reason[0] if reason else None,
            ),
        )
    return found


def verdict(content: str) -> Optional[bool]:
    """``True`` — Poradca agrees, ``False`` — he names what to fix, ``None`` — he did not say."""
    found = _DOHODA.findall(content or "")
    if not found:
        return None
    return not found[-1].casefold().startswith("nes")


def manazer_block(content: str) -> Optional[str]:
    """What Poradca wrote in ``<manazer>…</manazer>`` — ``None`` when he left nothing to the Manažér."""
    found = _MANAZER.search(content or "")
    return found.group(1).strip() if found else None


def manazer_only(content: str) -> Optional[str]:
    """DEV-548 — the sentence for the Manažér when Poradca left it to him with a topic of the fixed list, else
    ``None``."""
    reason = manazer_reason(manazer_block(content) or "")
    return reason[1] if reason else None


def plain(content: str) -> str:
    """Poradca's answer without the cockpit's blocks — what the Staviteľ and the Manažér read."""
    return _BLOCKS.sub("", content or "").strip()


def _norm(text: str) -> str:
    return " ".join((text or "").split()).casefold().strip(" .")


#: The mark the question to Poradca puts beside the option the Staviteľ recommends (:func:`_card_lines`).
RECOMMENDED_MARK = " (odporúča Staviteľ)"


def _matches(label: str, choice: str) -> bool:
    """DEV-680 — Poradca's choice is the option when it is the option's text, also with the mark he was shown beside it
    (08.12.2026 „Áno, zaradiť do tejto verzie (odporúča Staviteľ)“ became his own wording and the agreement was not
    seen)."""
    wanted = _norm(label)
    return _norm(choice) == wanted or _norm(choice.replace(RECOMMENDED_MARK.strip(), "")) == wanted


def _own_decision(choice: str) -> str:
    text = choice.strip()
    if text.casefold().startswith(OWN_DECISION.casefold()):
        text = text[len(OWN_DECISION) :].lstrip(" :—–-")
    return text.strip()


def decision_payload(decision: dict[str, Any], assessment: Assessment) -> dict[str, Any]:
    """The ``decide`` payload of Poradca's proposal for one card: one of its options, or his own decision word for
    word; his instruction is the card's note."""
    option = next((o for o in decision.get("options", []) if _matches(o.get("label", ""), assessment.choice)), None)
    payload: dict[str, Any] = {"decision_key": decision.get("key"), "via": VIA}
    if option is not None:
        payload["option_id"] = option.get("id")
    else:
        payload["free_text"] = _own_decision(assessment.choice)
    if assessment.instruction:
        payload["note"] = assessment.instruction
    return payload


def proposal_label(decision: dict[str, Any], assessment: Assessment, payload: dict[str, Any]) -> str:
    """DEV-680 — what the card says Poradca proposes: the option's own text when his choice is an option (without the
    mark he was shown beside it), else his own wording."""
    option_id = payload.get("option_id")
    for option in decision.get("options", []):
        if option_id is not None and option.get("id") == option_id:
            return str(option.get("label") or assessment.choice)
    return assessment.choice


def held_back(decisions: list[dict[str, Any]], for_manazer: set[str]) -> set[str]:
    """The cards that wait for the Manažér: his own and every card tied to one of them, either way and on through the
    ties — a choice Poradca made beside the Manažér's could contradict it (DEV-34)."""
    return set(_held_through(decisions, for_manazer))


def _held_through(decisions: list[dict[str, Any]], for_manazer: set[str]) -> dict[str, str]:
    """Each card :func:`held_back` holds → the Manažér's own card it is held for (itself for his own), the nearest one,
    the first in the cards' order on a tie."""
    ties: dict[str, set[str]] = {str(d.get("key")): set() for d in decisions}
    for d in decisions:
        key = str(d.get("key"))
        for r in d.get("related") or []:
            other = str(r.get("key"))
            if other in ties:
                ties[key].add(other)
                ties[other].add(key)
    order = [str(d.get("key")) for d in decisions]
    seeds = sorted(for_manazer, key=lambda k: order.index(k) if k in order else len(order))
    held = {key: key for key in seeds}
    queue = list(seeds)
    while queue:
        key = queue.pop(0)
        for other in sorted(ties.get(key, set()), key=order.index):
            if other not in held:
                held[other] = held[key]
                queue.append(other)
    return held


@dataclass(frozen=True)
class Held:
    """DEV-775 — why a card waits for the Manažér: the reason, and the number of his own card it is tied to."""

    reason: str
    tied_to: Optional[int] = None


def cards_for_manazer(
    decisions: list[dict[str, Any]],
    assessed: dict[int, Assessment],
    consultation: dict[str, Any],
    answered: Collection[str] = (),
) -> dict[str, Held]:
    """DEV-775 — the cards Poradca's assessment leaves to the Manažér → why: his own reason, or the card of his it is
    tied to (:func:`held_back`). The one count the notice and the screen both read; *answered* cards wait for nobody.
    Orthodox Register 0.2.0, 17.12.2026: the notice counted the ties, the screen only Poradca's own reasons — the card
    tied to the Manažér's came without „Schváliť“."""
    from backend.services import orchestrator

    own: dict[str, str] = {}
    for number, decision in enumerate(decisions, start=1):
        key = str(decision.get("key"))
        if key in answered:
            continue
        found = assessed.get(number)
        if found is None or not found.choice:
            own[key] = found.manazer if found is not None and found.manazer else NOT_ASSESSED
        elif found.manazer:
            own[key] = found.manazer
        elif orchestrator._answer_holds(consultation, decision_payload(decision, found).get("option_id")):
            own[key] = HOLD
    numbers = {str(d.get("key")): n for n, d in enumerate(decisions, start=1)}
    return {
        key: Held(own[key]) if key in own else Held(TIED.format(card=numbers[root]), numbers[root])
        for key, root in _held_through(decisions, set(own)).items()
        if key not in answered
    }


# ── what the build stopped on ────────────────────────────────────────────────────────────────────────────────────────


def _latest_from_agent(db: Session, version_id: uuid.UUID, kind: Optional[str] = None) -> Optional[PipelineMessage]:
    query = select(PipelineMessage).where(
        PipelineMessage.version_id == version_id, PipelineMessage.author == "ai_agent"
    )
    if kind is not None:
        query = query.where(PipelineMessage.kind == kind)
    return db.execute(query.order_by(PipelineMessage.seq.desc()).limit(1)).scalar_one_or_none()


def subject_of(db: Session, state: PipelineState) -> Optional[Subject]:
    """Where the build stands, if it is something the agreement settles."""
    from backend.services import orchestrator

    if state.status == "blocked" and state.block_reason == "decision_needed":
        found = orchestrator._latest_consultation(db, state.version_id)
        if found is None:
            return None
        consultation, seq = found
        objection = any(str(d.get("objection") or "").strip() for d in consultation.get("decisions", []))
        return Subject(rows.KIND_CARDS, seq, objection, consultation=consultation, stage=state.current_stage)
    if state.status == "blocked" and state.block_reason == "schema_approval":
        # DEV-701: a change of the database structure is the agreement's, as any other stop.
        asked = _latest_from_agent(db, state.version_id, "question")
        if asked is None:
            return None
        return Subject(rows.KIND_SCHEMA, int(asked.seq), text=str(asked.content or ""), stage=state.current_stage)
    if state.status == "blocked" and state.block_reason == "agent_question":
        asked = _latest_from_agent(db, state.version_id, "question")
        if asked is None:
            return None
        text = str(asked.content or "")
        return Subject(
            rows.KIND_QUESTION,
            int(asked.seq),
            text.lstrip().upper().startswith(QUESTION_OBJECTION),
            text=text,
            stage=state.current_stage,
        )
    if state.status != "awaiting_manazer" or state.mode == "conversation":
        return None
    actions = orchestrator.determine_available_actions(state)
    kind = (
        rows.KIND_SPEC
        if state.current_stage == "priprava" and "approve_spec" in actions
        else rows.KIND_PLAN
        if state.current_stage == "navrh" and "schvalit" in actions
        else None
    )
    if kind is None:
        return None
    closed = _latest_from_agent(db, state.version_id)
    if closed is None:
        return None
    return Subject(kind, int(closed.seq), text=str(closed.content or ""), stage=state.current_stage)


def _previous(db: Session, version_id: uuid.UUID, stage: str, kind: str) -> Optional[Agreement]:
    return db.execute(
        select(Agreement)
        .where(Agreement.version_id == version_id, Agreement.stage == stage, Agreement.kind == kind)
        .order_by(Agreement.created_at.desc(), Agreement.subject_seq.desc())
        .limit(1)
    ).scalar_one_or_none()


def round_for(db: Session, version_id: uuid.UUID, subject: Subject) -> int:
    """The round of this subject: the next one while the Staviteľ objects to Poradca's last answer (cards, a
    question) or Poradca returned the phase to him (the Špecifikácia, the plan); else a new topic, round 1. A card of
    Verifikácia is the next fix after the ones the agreement decided in a row (DEV-570)."""
    if is_fix_card(subject):
        return fixes_in_a_row(db, version_id, subject.seq) + 1
    previous = _previous(db, version_id, subject.stage, subject.kind)
    if previous is None:
        return 1
    if subject.kind in (rows.KIND_SPEC, rows.KIND_PLAN):
        going_on = previous.outcome == rows.RETURNED
    else:
        going_on = subject.objection and previous.outcome == rows.AGREED
    return previous.round + 1 if going_on else 1


# ── the question to Poradca ──────────────────────────────────────────────────────────────────────────────────────────


def _card_lines(cards: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for number, card in enumerate(cards, start=1):
        lines.append(f"\nKarta {number}: {card.get('question', '')}")
        if card.get("explanation"):
            lines.append(f"Vysvetlenie: {card['explanation']}")
        # DEV-828 — the card's technical detail, as the Manažér's card shows it: it carries the failed check's output.
        # 21.12.2026 NEX Archive 0.1.0 — the card held Docker's refusal of a mount, Poradca saw only „Skúška po
        # spustení zlyhala“ and judged the failure had no output.
        if str(card.get("technical_detail") or "").strip():
            lines.append(f"Technický detail: {card['technical_detail']}")
        if str(card.get("objection") or "").strip():
            lines.append(f"Staviteľ nesúhlasí s tvojím návrhom z predošlého kola: {card['objection']}")
        for option in card.get("options", []):
            mark = RECOMMENDED_MARK if option.get("recommended") else ""
            detail = f" — {option['detail']}" if option.get("detail") else ""
            lines.append(f"- {option.get('label', '')}{mark}{detail}")
        if str(card.get("rationale") or "").strip():
            lines.append(f"Zdôvodnenie odporúčania: {card['rationale']}")
    return lines


def question_for(subject: Subject, round_: int, rounds: int) -> str:
    common = {"round": round_, "rounds": rounds, "topics": MANAZER_TOPICS}
    if subject.kind == rows.KIND_CARDS:
        cards = (subject.consultation or {}).get("decisions", [])
        return (
            "\n".join([CARDS_HEAD.format(count=len(cards), **common), *_card_lines(cards)])
            + COCKPIT_FAULT_HINT
            + HUMAN_HINT
        )
    if subject.kind == rows.KIND_QUESTION:
        return (
            QUESTION_HEAD.format(question=subject.text, **common) + COCKPIT_FAULT_HINT + OTHER_PROJECT_HINT + HUMAN_HINT
        )
    if subject.kind == rows.KIND_SCHEMA:
        return SCHEMA_HEAD.format(change=subject.text, **common) + COCKPIT_FAULT_HINT + HUMAN_HINT
    text = APPROVAL_HEAD.format(phase=PHASE[subject.kind], what=WHAT[subject.kind], **common)
    if round_ > 1 and subject.text.strip():
        text += APPROVAL_REPLY.format(reply=subject.text.strip())
    return text + COCKPIT_FAULT_HINT + HUMAN_HINT


# ── a round ──────────────────────────────────────────────────────────────────────────────────────────────────────────


def start_if_wanted(db: Session, version_id: uuid.UUID, *, poradca_problems: Collection[str]) -> Optional[Agreement]:
    """Hand what the Staviteľ stopped on to Poradca — once per stop, for an account with the agreement. Must run inside
    the event loop (Poradca answers in the background; :func:`settle` goes on with his answer).

    ``poradca_problems`` — what keeps Poradca from running, asked by the caller off the loop
    (``readiness.problems_off_the_loop``, DEV-834): the check waits for dockerd, the session stays here."""
    from backend.services.poradca import review, runner

    state = db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()
    if state is None or not wanted(db, version_id):
        return None
    subject = subject_of(db, state)
    if subject is None:
        return None
    existing = db.execute(
        select(Agreement).where(
            Agreement.version_id == version_id,
            Agreement.kind == subject.kind,
            Agreement.subject_seq == subject.seq,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    round_, rounds = round_for(db, version_id, subject), max_rounds(db)
    record = Agreement(
        version_id=version_id, stage=subject.stage, kind=subject.kind, subject_seq=subject.seq, round=round_
    )
    db.add(record)
    if round_ > rounds:
        _close(
            db,
            state,
            record,
            rows.ESCALATED,
            (FIX_ESCALATED if is_fix_card(subject) else ESCALATED).format(rounds=rounds),
        )
        db.commit()
        _announce_later(version_id)
        return record
    if poradca_problems:
        _close(db, state, record, rows.FAILED, NOT_READY.format(why="; ".join(poradca_problems)))
        db.commit()
        _announce_later(version_id)
        return record
    owner = owner_of(db, version_id)
    version = db.get(Version, version_id)
    project = db.get(Project, version.project_id)
    conversation_id = review.find(db, project_id=project.id, author_id=owner.id, version_id=version_id)
    if conversation_id is None:
        stage = review.stage_of(db, version_id)
        conversation = runner.new_conversation(
            db, project=project, author=owner, version_id=version_id, title=review.title(version.version_number, stage)
        )
        conversation.review_stage = stage
        db.flush()
    else:
        from backend.db.models.poradca import PoradcaConversation

        conversation = db.get(PoradcaConversation, conversation_id)
    record.conversation_id = conversation.id
    db.commit()
    try:
        _human, answer = runner.ask(db, conversation, question_for(subject, round_, rounds), owner, on_done=settle)
    except runner.PoradcaBusy:
        _close(db, state, record, rows.FAILED, BUSY)
        db.commit()
        _announce_later(version_id)
        return record
    record.answer_message_id = answer.id
    db.commit()
    logger.info("version %s: %s handed to Poradca, round %d of %d", version_id, subject.kind, round_, rounds)
    return record


def _notices(db: Session, version_id: uuid.UUID) -> list[PipelineMessage]:
    """The words of the agreement for the Manažér — the cockpit's notices of the rounds."""
    found = db.execute(
        select(PipelineMessage)
        .where(
            PipelineMessage.version_id == version_id,
            PipelineMessage.author == "system",
            PipelineMessage.recipient == "manazer",
        )
        .order_by(PipelineMessage.seq.desc())
        .limit(20)
    ).scalars()
    return [m for m in found if isinstance(m.payload, dict) and "agreement" in m.payload]


async def _announce_notices(db: Session, version_id: uuid.UUID, before: set[uuid.UUID]) -> None:
    """The notices written since ``before`` to the screens — the actions announce their own messages themselves."""
    from backend.services import pipeline_publish

    fresh = {m.id for m in _notices(db, version_id) if m.id not in before}
    if fresh:
        await pipeline_publish.announce(db, version_id, pipeline_publish.message_ids(db, version_id) - fresh)


def _announce_later(version_id: uuid.UUID) -> None:
    """A round that closed at once (no rounds left, Poradca not ready or busy) — its notice to the screens."""
    import asyncio

    from backend.db.session import SessionLocal

    async def run() -> None:
        with SessionLocal() as db:
            await _announce_notices(db, version_id, set())

    try:
        asyncio.get_running_loop().create_task(run())
    except RuntimeError:  # no loop (a script, a test without one) — the screen reads it on its next load
        pass


def _close(db: Session, state: PipelineState, record: Agreement, outcome: str, reason: Optional[str]) -> None:
    """End the round; a round that leaves the decision to the Manažér tells him why, in the build's conversation."""
    from backend.services import orchestrator

    record.outcome, record.reason = outcome, reason
    if reason and outcome in (rows.MANAZER, rows.ESCALATED, rows.FAILED):
        orchestrator._record_message(
            db,
            version_id=state.version_id,
            stage=state.current_stage,
            author="system",
            recipient="manazer",
            kind="notification",
            content=reason,
            payload={"agreement": {"kind": record.kind, "round": record.round, "outcome": outcome}},
        )


async def settle(answer_id: uuid.UUID) -> None:
    """Go on with Poradca's answer once it is saved (``runner.ask``'s ``on_done``) — in a session of its own."""
    from backend.db.session import SessionLocal

    with SessionLocal() as db:
        await settle_in(db, answer_id)


async def settle_in(db: Session, answer_id: uuid.UUID) -> None:
    """What came of Poradca's answer is the round's outcome; nothing here raises into the build."""
    from backend.db.models.poradca import DONE, PoradcaMessage
    from backend.services import pipeline_publish

    record = db.execute(select(Agreement).where(Agreement.answer_message_id == answer_id)).scalar_one_or_none()
    if record is None or record.outcome != rows.ASKING:
        return
    state = db.execute(select(PipelineState).where(PipelineState.version_id == record.version_id)).scalar_one_or_none()
    message = db.get(PoradcaMessage, answer_id)
    before = pipeline_publish.message_ids(db, record.version_id)
    known = {m.id for m in _notices(db, record.version_id)}
    subject = subject_of(db, state) if state is not None else None
    if state is None or subject is None or (subject.kind, subject.seq) != (record.kind, record.subject_seq):
        record.outcome, record.reason = rows.MANAZER, MOVED_ON
        db.commit()
        return
    if message is None or message.status != DONE:
        _close(db, state, record, rows.FAILED, NO_ANSWER)
        db.commit()
        await pipeline_publish.announce(db, record.version_id, before)
        await _tell_the_manazer(db, record)
        return
    rounds = max_rounds(db)
    _say(db, state, record, message.content, rounds)
    db.commit()
    await pipeline_publish.announce(db, record.version_id, before)
    try:
        from backend.services import action_labels, cockpit_fault, project_wait
        from backend.services.pipeline_ws import registry

        other = (
            project_wait.for_other_project(db, state.version_id, message.content)
            if record.kind == rows.KIND_QUESTION
            else None
        )
        if cockpit_fault.proposed(message.content):
            # DEV-549: a fault of the cockpit — the ticket, and the build waits for the fix before anything else.
            await cockpit_fault.stop_for_the_fix(db, state, record, message)
        elif other is not None:
            # DEV-571: the question stands on another project — its ticket waits for the Manažér's click.
            sentence = project_wait.stop_for_the_other_project(db, state, record.subject_seq, message, *other)
            _close(db, state, record, rows.MANAZER, action_labels.say(db, state, sentence))
            db.commit()
            await registry.broadcast(
                state.version_id,
                {"type": "state_changed", "state": action_labels.read_state(db, state).model_dump(mode="json")},
            )
        elif record.kind == rows.KIND_CARDS:
            await _settle_cards(db, state, record, subject, message.content)
        elif record.kind == rows.KIND_QUESTION:
            await _settle_question(db, state, record, message.content, rounds)
        elif record.kind == rows.KIND_SCHEMA:
            await _settle_schema(db, state, record, message.content, rounds)
        else:
            await _settle_approval(db, state, record, message.content, rounds)
    except Exception as exc:  # the decision stays with the Manažér, said why (RunnerBusy, a refused action, …)
        logger.exception("version %s: the agreement could not apply Poradca's answer", record.version_id)
        db.rollback()
        record = db.get(Agreement, record.id)
        state = db.execute(select(PipelineState).where(PipelineState.version_id == record.version_id)).scalar_one()
        _close(db, state, record, rows.FAILED, NOT_APPLIED.format(why=str(exc)[:160] or type(exc).__name__))
    db.commit()
    await _announce_notices(db, record.version_id, known)
    await _tell_the_manazer(db, record)


#: DEV-681 — the outcomes that leave the stop to the Manažér. Only these call him on Telegram: agreed and returned go on
#: without him, and a fault of the cockpit is told to the technical team by its own escalation.
MANAZERS_TURN = (rows.MANAZER, rows.ESCALATED, rows.FAILED)


async def _tell_the_manazer(db: Session, record: Agreement) -> None:
    """DEV-681 — the round left the stop to the Manažér: he is told now, as the stop itself would have told him (the
    runner held the Telegram back while Poradca assessed — :func:`pipeline_runner.waits_on_others`). The same nudge
    with its presence and recipients (:func:`pipeline_runner._maybe_notify`); nothing here raises into the agreement."""
    if record.outcome not in MANAZERS_TURN:
        return
    from backend.services import pipeline_runner

    try:
        state = db.execute(
            select(PipelineState).where(PipelineState.version_id == record.version_id)
        ).scalar_one_or_none()
        if state is not None:
            await pipeline_runner._maybe_notify(db, record.version_id, state)
    except Exception:  # noqa: BLE001 — a Telegram never sinks the round
        logger.exception("version %s: the Manažér could not be told the stop is his", record.version_id)


def _say(db: Session, state: PipelineState, record: Agreement, content: str, rounds: int) -> None:
    """Poradca's answer in the build's conversation — Riadiace centrum shows it beside the Staviteľ's words."""
    from backend.services import orchestrator

    orchestrator._record_message(
        db,
        version_id=state.version_id,
        stage=state.current_stage,
        author="poradca",
        recipient="ai_agent",
        kind="notification",
        content=POSITION_ROUND.format(round=record.round, rounds=rounds, answer=plain(content)),
        payload={"agreement": {"kind": record.kind, "round": record.round, "rounds": rounds}},
    )


async def _settle_cards(db: Session, state: PipelineState, record: Agreement, subject: Subject, content: str) -> None:
    from backend.services import orchestrator, pipeline_publish

    decisions = (subject.consultation or {}).get("decisions", [])
    answered = orchestrator._consultation_answers(db, state.version_id, subject.seq)
    assessed = parse_cards(content)
    held = cards_for_manazer(decisions, assessed, subject.consultation or {}, answered)
    numbers = {str(d.get("key")): n for n, d in enumerate(decisions, start=1)}
    left = [f"karta {numbers[k]} ({held[k].reason})" for k in sorted(held, key=lambda k: numbers[k])]
    for number, decision in enumerate(decisions, start=1):
        key = str(decision.get("key"))
        if key in answered or key in held:
            continue
        await pipeline_publish.apply_and_publish(
            db, state.version_id, "decide", decision_payload(decision, assessed[number])
        )
    db.refresh(state)
    if left:
        _close(db, state, record, rows.MANAZER, CARDS_FOR_MANAZER.format(list=", ".join(left)))
    else:
        record.outcome = rows.AGREED


async def _settle_question(db: Session, state: PipelineState, record: Agreement, content: str, rounds: int) -> None:
    from backend.services import pipeline_publish

    only = manazer_only(content)
    if only is not None:
        _close(db, state, record, rows.MANAZER, MANAZER_ONLY.format(why=only))
        return
    if not plain(content) and manazer_block(content) is not None:
        _close(db, state, record, rows.FAILED, WITHOUT_TOPIC.format(why=manazer_block(content) or "bez dôvodu"))
        return
    text = POSITION_ROUND.format(round=record.round, rounds=rounds, answer=plain(content)) + QUESTION_ANSWER_TAIL
    await pipeline_publish.apply_and_publish(db, state.version_id, "answer", {"text": text, "via": VIA})
    record.outcome = rows.AGREED


async def _settle_schema(db: Session, state: PipelineState, record: Agreement, content: str, rounds: int) -> None:
    """DEV-701 — Poradca approves the database change (the engine writes it into the Knowledge Base and the Staviteľ
    goes on) or returns it with his points; a change that throws customer data away is the Manažér's."""
    from backend.services import pipeline_publish

    only = manazer_only(content)
    if only is not None:
        _close(db, state, record, rows.MANAZER, MANAZER_ONLY.format(why=only))
        return
    agrees = verdict(content)
    if agrees is None:
        _close(db, state, record, rows.FAILED, NO_VERDICT)
        return
    if agrees:
        await pipeline_publish.apply_and_publish(db, state.version_id, "schvalit_schemu", {"via": VIA})
        record.outcome = rows.AGREED
        return
    head = POSITION_ROUND.format(round=record.round, rounds=rounds, answer=plain(content))
    await pipeline_publish.apply_and_publish(
        db, state.version_id, "answer", {"text": SCHEMA_RETURN.format(head=head), "via": VIA}
    )
    record.outcome = rows.RETURNED


async def _settle_approval(db: Session, state: PipelineState, record: Agreement, content: str, rounds: int) -> None:
    from backend.services import orchestrator, pipeline_publish

    only = manazer_only(content)
    if only is not None:
        _close(db, state, record, rows.MANAZER, MANAZER_ONLY.format(why=only))
        return
    agrees = verdict(content)
    if agrees is None:
        _close(db, state, record, rows.FAILED, NO_VERDICT)
        return
    common = {"round": record.round, "rounds": rounds}
    if agrees:
        stage = state.current_stage
        await pipeline_publish.apply_and_publish(
            db,
            state.version_id,
            APPROVE_ACTION[record.kind],
            {"via": VIA, "comment": APPROVED.format(what=WHAT[record.kind], **common)},
        )
        orchestrator._record_message(
            db,
            version_id=state.version_id,
            stage=stage,
            author="system",
            recipient="manazer",
            kind="notification",
            content=APPROVED_NOTICE.format(what=WHAT[record.kind], **common),
            payload={"agreement": {"kind": record.kind, "round": record.round, "outcome": rows.AGREED}},
        )
        record.outcome = rows.AGREED
        return
    findings = plain(content)
    await pipeline_publish.apply_and_publish(
        db,
        state.version_id,
        "uprav",
        {"via": VIA, "comment": RETURN_HEAD.format(what=WHAT_ACCUSATIVE[record.kind], findings=findings, **common)},
    )
    record.outcome = rows.RETURNED


# ── the step to Verifikácia (DEV-570) ────────────────────────────────────────────────────────────────────────────────


async def step_to_verification(db: Session, version_id: uuid.UUID) -> bool:
    """DEV-570 — for an account with the agreement, take the step the Manažér would take by „Prejsť na overenie“ once
    Programovanie ended and its CI is green; ``True`` when it was taken.

    The CI watcher calls it right after it settled the wait (``pipeline_runner.settle_ci_waits``). Only the plain end
    of Programovanie with a green CI at the repo's HEAD — a red or unknown CI, a card, a question or a pause stay as
    they are. Never raises into the watcher: a refused step is said to the Manažér and the button stays his."""
    from backend.services import action_labels, orchestrator, pipeline_publish

    state = db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()
    if (
        state is None
        or not wanted(db, version_id)
        or state.mode == "conversation"
        or state.current_stage != "programovanie"
        or state.status != "awaiting_manazer"
        or state.ci_pending_since is not None
        or "schvalit" not in orchestrator.determine_available_actions(state)
        or not orchestrator.build_readiness(db, version_id)[0]  # tasks remain: the board offers „Pokračovať“
        or await orchestrator.programovanie_ci_green(db, version_id) is None
    ):
        return False
    rounds, fix = max_rounds(db), fixes_in_a_row(db, version_id)
    comment = STEP_AFTER_FIX.format(fix=fix, rounds=rounds) if fix else STEP.format(rounds=rounds)
    try:
        await pipeline_publish.apply_and_publish(
            db, version_id, "schvalit", {"via": VIA, "by": BY_COCKPIT, "comment": comment}
        )
    except Exception as exc:  # the step stays the Manažér's, said why (RunnerBusy, a refused action, …)
        logger.exception("version %s: the cockpit could not step to Verifikácia", version_id)
        db.rollback()
        before = pipeline_publish.message_ids(db, version_id)
        orchestrator._record_message(
            db,
            version_id=version_id,
            stage="programovanie",
            author="system",
            recipient="manazer",
            kind="notification",
            content=STEP_REFUSED.format(
                why=str(exc)[:160] or type(exc).__name__, button=action_labels.press("schvalit")
            ),
            payload={"phase": "programovanie"},
        )
        db.commit()
        await pipeline_publish.announce(db, version_id, before)
        return False
    return True


def ci_fixes_in_a_row(db: Session, version_id: uuid.UUID) -> int:
    """DEV-939 — how many returns after a red CI the agreement made in a row since the last green CI after
    Programovanie, counted back from the latest; a return the Manažér pressed himself ends the row — his press starts
    the count anew."""
    green = db.execute(
        select(PipelineMessage.seq)
        .where(
            PipelineMessage.version_id == version_id,
            PipelineMessage.stage == "programovanie",
            PipelineMessage.payload["ci_gate"].astext == "green",
        )
        .order_by(PipelineMessage.seq.desc())
        .limit(1)
    ).scalar_one_or_none()
    returns = db.execute(
        select(PipelineMessage.author)
        .where(
            PipelineMessage.version_id == version_id,
            PipelineMessage.kind == "return",
            PipelineMessage.payload["ci_red_fix"].astext == "true",
            PipelineMessage.seq > (green if green is not None else -1),
        )
        .order_by(PipelineMessage.seq.desc())
    ).scalars()
    count = 0
    for author in returns:
        if author != "system":
            break
        count += 1
    return count


async def fix_red_ci(db: Session, version_id: uuid.UUID) -> bool:
    """DEV-939 — for an account with the agreement, take the step the Manažér would take by „Vrátiť Staviteľovi na
    opravu“ once Programovanie ended and its CI is red; ``True`` when it was taken.

    26.12.2026 Shopping Assistant 0.1.0: the green CI went to Verifikácia by itself (DEV-570), the red one waited for
    the Manažér's press — a press that carries no decision, the Staviteľ always gets the same brief — and he read it
    as „vraciam a nepomáha to“. As the fixes after Verifikácia, at most :func:`max_rounds` in a row; then the Manažér
    decides. The CI watcher calls it after it settled the wait (``pipeline_runner.settle_ci_waits``). Never raises."""
    from backend.services import action_labels, orchestrator, pipeline_publish

    state = db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()
    if (
        state is None
        or not wanted(db, version_id)
        or state.mode == "conversation"
        or state.current_stage != "programovanie"
        or state.status != "awaiting_manazer"
        or state.ci_pending_since is not None
        # the condition the board offers the button on and its handler takes it on — a red CI of the repo's HEAD
        or orchestrator.programovanie_ci_red(db, version_id) is None
    ):
        return False
    rounds, done = max_rounds(db), ci_fixes_in_a_row(db, version_id)
    button = action_labels.press("opravit_podla_ci")

    async def _tell(content: str) -> None:
        before = pipeline_publish.message_ids(db, version_id)
        orchestrator._record_message(
            db,
            version_id=version_id,
            stage="programovanie",
            author="system",
            recipient="manazer",
            kind="notification",
            content=content,
            payload={"phase": "programovanie", "ci_red_fix_by": BY_COCKPIT},
        )
        db.commit()
        await pipeline_publish.announce(db, version_id, before)

    if done >= rounds:
        await _tell(CI_FIX_EXHAUSTED.format(rounds=rounds, button=button))
        return False
    try:
        await pipeline_publish.apply_and_publish(db, version_id, "opravit_podla_ci", {"via": VIA, "by": BY_COCKPIT})
    except Exception as exc:  # the return stays the Manažér's, said why (RunnerBusy, a refused action, …)
        logger.exception("version %s: the cockpit could not return the red CI to the Staviteľ", version_id)
        db.rollback()
        await _tell(CI_FIX_REFUSED.format(why=str(exc)[:160] or type(exc).__name__, button=button))
        return False
    await _tell(CI_FIX.format(fix=done + 1, rounds=rounds))
    return True


def handled(db: Session, version_id: uuid.UUID, seq: int) -> bool:
    """Were the cards of the consultation at ``seq`` handed to Poradca in the agreement?"""
    return (
        db.execute(
            select(Agreement.id).where(
                Agreement.version_id == version_id,
                Agreement.kind == rows.KIND_CARDS,
                Agreement.subject_seq == seq,
            )
        ).first()
        is not None
    )


# ── while Poradca assesses (DEV-640) ─────────────────────────────────────────────────────────────────────────────────

#: What Poradca assesses, as the sentences of the screen name it.
ASSESSED = {
    rows.KIND_CARDS: "karty rozhodnutí",
    rows.KIND_QUESTION: "otázku Staviteľa",
    rows.KIND_SPEC: "Špecifikáciu",
    rows.KIND_PLAN: "Návrh",
    rows.KIND_SCHEMA: "zmenu štruktúry databázy",
}
#: The state's sentence while Poradca assesses where the build stopped.
ASSESSING = "Poradca posudzuje {what} — kým neodpovie, nič sa neschvaľuje ani neposiela ďalej."
#: What an action meets meanwhile.
ASSESSING_REFUSAL = "Poradca ešte posudzuje {what} — počkaj na jeho odpoveď. Nič sa neodoslalo."


def assessing(db: Session, state: Optional[PipelineState]) -> Optional[Agreement]:
    """DEV-640 — the round in which Poradca assesses where the build stands now; ``None`` when he does not.

    Director 05.12.2026, NEX Manager 1.9.0: „poradca ešte rozmýšľa ale systém už dáva možnosť schváliť. Následne Poradca
    nesúhlasil …“ — for 72 seconds „Schváliť plán“ stood under a plan Poradca then returned with two faults. Any move of
    the build in that time throws his answer away (:data:`MOVED_ON`), so while he assesses the build is his: the board
    offers nothing (:func:`backend.api.routes.pipeline._board`) and ``apply_action`` refuses a person's action. The
    round always ends — an answer, a failure, or after a restart the question asked again (DEV-578)."""
    if state is None:
        return None
    subject = subject_of(db, state)
    if subject is None:
        return None
    return db.execute(
        select(Agreement).where(
            Agreement.version_id == state.version_id,
            Agreement.kind == subject.kind,
            Agreement.subject_seq == subject.seq,
            Agreement.outcome == rows.ASKING,
        )
    ).scalar_one_or_none()


def assessing_sentence(db: Session, state: Optional[PipelineState]) -> Optional[str]:
    """The state's sentence while Poradca assesses — it names no button, the board offers none."""
    record = assessing(db, state)
    return None if record is None else ASSESSING.format(what=ASSESSED[record.kind])


def refusal_while_assessing(
    db: Session, state: PipelineState, payload: dict[str, Any], acting_user: Optional[User]
) -> Optional[str]:
    """Why an action may not move the build now; ``None`` when it may. Only the agreement itself goes on while Poradca
    assesses — it applies his answer (``via`` the agreement, no person behind it, :func:`orchestrator._speaker`)."""
    if payload.get("via") == VIA and acting_user is None:
        return None
    record = assessing(db, state)
    return None if record is None else ASSESSING_REFUSAL.format(what=ASSESSED[record.kind])


# ── what the screen reads ────────────────────────────────────────────────────────────────────────────────────────────


#: DEV-557 — the outcomes that leave the step to the Manažér.
LEFT_TO_MANAZER = (rows.MANAZER, rows.ESCALATED, rows.FAILED)
#: The longest brief „Vrátiť Staviteľovi s bodmi Poradcu“ sends.
RETURN_BRIEF_MAX = 6000
RETURN_BRIEF = (
    "Poradca {what} neodporučil schváliť. Zapracuj jeho body a daj {what} posúdiť znova. Jeho posúdenie:\n\n{points}"
)


def _advice(record: Agreement, content: str) -> dict[str, Any]:
    """DEV-557 — what Poradca advises the Manažér on a Špecifikácia or a plan left to him: send it back with his points,
    or approve it; his own words; and the brief the return sends. Nothing for other topics or without his verdict.

    30.11.2026 NEX DualBook 0.2.0: Poradca did not recommend the plan, the Auditor found nothing blocking, the plan
    changes the database (Ri approves) — the screen offered „Schváliť plán“ and said nothing of what to do next. The
    Director: „ešte stále nie je mi jasné, aký je ďaľší krok.“"""
    if record.kind not in CLOSED_WORDS or record.outcome not in LEFT_TO_MANAZER or not content:
        return {}
    found = verdict(content)
    if found is None:
        return {}
    advice: dict[str, Any] = {
        "advice": "approve" if found else "return",
        "advice_words": _poradca_words(content, record.kind) or None,
    }
    if not found:
        advice["return_brief"] = _short(
            RETURN_BRIEF.format(what=WHAT_ACCUSATIVE[record.kind], points=plain(content)), RETURN_BRIEF_MAX
        )
    return advice


def current(db: Session, version_id: uuid.UUID) -> Optional[dict[str, Any]]:
    """The round of where the build stands now — for Riadiace centrum: Poradca answering, or why the Manažér decides,
    and Poradca's proposals for the cards left to him. ``None`` when the agreement has nothing to say there."""
    state = db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()
    subject = subject_of(db, state) if state is not None else None
    if subject is None:
        return None
    record = db.execute(
        select(Agreement).where(
            Agreement.version_id == version_id,
            Agreement.kind == subject.kind,
            Agreement.subject_seq == subject.seq,
        )
    ).scalar_one_or_none()
    if record is None:
        return None
    proposals: list[dict[str, Any]] = []
    if record.kind == rows.KIND_CARDS and record.answer_message_id is not None:
        from backend.db.models.poradca import PoradcaMessage

        message = db.get(PoradcaMessage, record.answer_message_id)
        assessed = parse_cards(message.content if message is not None else "")
        decisions = (subject.consultation or {}).get("decisions", [])
        # DEV-775 — counted as when the round settled: an answer given since (the Manažér's card 1) does not let a card
        # tied to it go; the cards Poradca decided are answered and no longer on the screen.
        held = cards_for_manazer(decisions, assessed, subject.consultation or {})
        for number, decision in enumerate(decisions, start=1):
            found = assessed.get(number)
            if found is None or not found.choice:
                continue
            payload = decision_payload(decision, found)
            waits = held.get(str(decision.get("key")))
            proposals.append(
                {
                    "key": str(decision.get("key")),
                    "number": number,
                    "label": proposal_label(decision, found, payload),
                    "why": found.why,
                    "instruction": found.instruction,
                    "option_id": payload.get("option_id"),
                    "free_text": payload.get("free_text"),
                    "manazer": waits.reason if waits is not None else None,
                    "tied_to": waits.tied_to if waits is not None else None,
                    "category": found.category,
                }
            )
    advice: dict[str, Any] = {}
    if record.kind in CLOSED_WORDS and record.answer_message_id is not None:
        from backend.db.models.poradca import PoradcaMessage

        answer = db.get(PoradcaMessage, record.answer_message_id)
        advice = _advice(record, str(answer.content or "") if answer is not None else "")
    return {
        **advice,
        "kind": record.kind,
        "round": record.round,
        "rounds": max_rounds(db),
        "outcome": record.outcome,
        "reason": record.reason,
        "conversation_id": record.conversation_id,
        "proposals": proposals,
    }


# ── the dialog as Riadiace centrum shows it (DEV-547, DEV-553, DEV-554) ──────────────────────────────────────────────

#: How long the technical text of a step may be — the rest is in the build's conversation.
DIALOG_TEXT_MAX = 1500
#: How long the human sentence of a step may be.
HUMAN_MAX = 400
#: What the Špecifikácia and the plan are called as topics.
TOPIC_TITLES = {
    rows.KIND_SPEC: "Špecifikácia",
    rows.KIND_PLAN: "Návrh (plán stavby)",
    rows.KIND_SCHEMA: "Zmena štruktúry databázy",
}
#: The colour a topic ends in — the cockpit's palette (Director 29.11.2026: „ak sa dohdonú výsledok zelenou farbou, ak
#: sa nepodarilo dohodnúť červenou farbou … fialovú farbu“); a round still on the way is the one speaking.
TOPIC_STATUS = {
    rows.ASKING: "poradca",
    rows.RETURNED: "stavitel",
    rows.AGREED: "agreed",
    rows.MANAZER: "manazer",
    rows.ESCALATED: "disagreed",
    rows.FAILED: "disagreed",
    rows.COCKPIT: "cockpit",
}
#: DEV-554 — what came of an agreed step, in a sentence.
AGREED_RESULT = {
    rows.KIND_CARDS: "Dohodli sa — pokračuje sa podľa návrhu Poradcu.",
    rows.KIND_QUESTION: "Dohodli sa — Staviteľ pokračuje s odpoveďou Poradcu.",
    rows.KIND_SPEC: "Dohodli sa — Špecifikácia je schválená.",
    rows.KIND_PLAN: "Dohodli sa — plán stavby je schválený.",
    rows.KIND_SCHEMA: "Dohodli sa — zmena štruktúry databázy je schválená a zapísaná do Znalostnej bázy.",
}
RETURNED_RESULT = "Poradca vrátil Staviteľovi body na doplnenie."
#: What the Staviteľ says when he closes a phase, in a sentence (his full closing stays in the details).
CLOSED_WORDS = {
    rows.KIND_SPEC: "Špecifikácia je hotová — posúď ju, prosím.",
    rows.KIND_PLAN: "Plán stavby je hotový — posúď ho, prosím.",
}
_CODE_SPAN = re.compile(r"`[^`]*`")
_SPACE_BEFORE_MARK = re.compile(r"\s+([?.!,;:…])")


def _short(text: str, limit: int = DIALOG_TEXT_MAX) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _first_words(text: str) -> str:
    """The first paragraph of a text — the Staviteľ starts a question and an objection with a sentence for the Manažér
    (his charter) — without code spans, on one line."""
    paragraph = (text or "").strip().split("\n\n", 1)[0]
    words = _SPACE_BEFORE_MARK.sub(r"\1", " ".join(_CODE_SPAN.sub("", paragraph).split()))
    return _short(words, HUMAN_MAX)


def human_summary(content: str) -> Optional[str]:
    """DEV-554 — Poradca's sentence for the Manažér (``<pre-manazera>``); ``None`` without one."""
    match = _HUMAN.search(content or "")
    text = " ".join(match.group(1).split()) if match else ""
    return _short(text, HUMAN_MAX) if text else None


def technical(content: str) -> str:
    """Poradca's answer for the Staviteľ, readable: his cards as „Karta N“ with their lines, without the cockpit's
    blocks and the sentence for the Manažér."""
    text = _POSUDOK.sub(lambda m: f"Karta {m.group(1)}:\n{m.group(2).strip()}", content or "")
    return _short(plain(text))


def _cards_of(message: Optional[PipelineMessage]) -> list[dict[str, Any]]:
    return list((((message.payload or {}).get("consultation") or {}).get("decisions") or [])) if message else []


def _builder_detail(message: Optional[PipelineMessage], kind: str) -> str:
    """What the Staviteľ said in a round, whole: his cards (with his objections and recommendations), his question, or
    what he said when he closed the phase."""
    if message is None:
        return ""
    if kind == rows.KIND_CARDS:
        lines = []
        for number, card in enumerate(_cards_of(message), start=1):
            recommended = next((o.get("label") for o in card.get("options") or [] if o.get("recommended")), None)
            line = f"Karta {number}: {card.get('question', '')}"
            if recommended:
                line += f" — navrhujem: {recommended}"
            if str(card.get("objection") or "").strip():
                line += f" (nesúhlasím s tvojím návrhom: {card['objection']})"
            lines.append(line)
        return _short("\n".join(lines))
    return _short(str(message.content or ""))


def _builder_words(message: Optional[PipelineMessage], kind: str, round_: int) -> str:
    """DEV-554 — what the Staviteľ said in a round, in a sentence or two for the Manažér."""
    if message is None:
        return ""
    if kind == rows.KIND_CARDS:
        parts = []
        for card in _cards_of(message):
            objection = str(card.get("objection") or "").strip()
            if objection:
                parts.append(f"Nesúhlasím s návrhom Poradcu: {_first_words(objection)}")
                continue
            recommended = next((o.get("label") for o in card.get("options") or [] if o.get("recommended")), None)
            question = " ".join(str(card.get("question", "")).split())
            parts.append(f"{question} Navrhujem: {recommended}." if recommended else question)
        return _short("\n".join(parts), HUMAN_MAX * 2)
    if kind in CLOSED_WORDS:
        if round_ > 1:
            return f"Zapracoval som tvoje body. {CLOSED_WORDS[kind]}"
        return CLOSED_WORDS[kind]
    return _first_words(str(message.content or ""))


def _poradca_words(content: str, kind: str) -> str:
    """DEV-554 — Poradca's answer for the Manažér: his own sentence, else what can be said of it without his words (an
    answer written before he was asked for one)."""
    from backend.services import cockpit_fault

    said = human_summary(content)
    if said:
        return said
    if cockpit_fault.proposed(content):
        from backend.services.poradca.handoff import ticket_proposal

        return f"Našiel som chybu NEX Studio Visual, nie aplikácie: {ticket_proposal(content).title}"
    if kind == rows.KIND_CARDS:
        cards = parse_cards(content)
        return _short(
            "\n".join(f"Karta {n}: {a.choice}" for n, a in sorted(cards.items()) if a.choice), HUMAN_MAX
        ) or _first_words(plain(content))
    # DEV-556: his own first paragraph — never a sentence of what came of it (the topic's result says that, and why
    # the Manažér decides): 30.11.2026 NEX DualBook's plan stood at the Manažér while the dialog wrote for Poradca
    # „vraciam body na doplnenie“ and hid his „Návrh zatiaľ neodporúčam schváliť …“.
    first = _first_words(plain(content))
    if first:
        return first
    reason = manazer_only(content)
    if reason:
        return f"Toto rozhoduje Manažér — {reason}"
    found = verdict(content) if kind in CLOSED_WORDS else None
    if found is True:
        return "Súhlasím."
    if found is False:
        return "Nesúhlasím."
    return ""


def _result(record: Agreement) -> Optional[str]:
    """DEV-554 — how a topic ended, in a sentence; ``None`` while it goes on."""
    if record.outcome == rows.AGREED:
        return AGREED_RESULT[record.kind]
    if record.outcome == rows.RETURNED:
        return RETURNED_RESULT
    if record.outcome == rows.ASKING:
        return None
    return record.reason


def _title(message: Optional[PipelineMessage], kind: str) -> str:
    if kind in TOPIC_TITLES:
        return TOPIC_TITLES[kind]
    if message is None:
        return "Otázka Staviteľa"
    if kind == rows.KIND_CARDS:
        cards = _cards_of(message)
        first = str(cards[0].get("question", "")) if cards else "Karty rozhodnutí"
        return first + (f" (a {len(cards) - 1} ďalšie)" if len(cards) > 1 else "")
    first = (str(message.content or "").strip().splitlines() or [""])[0]
    return " ".join(_CODE_SPAN.sub("", first).split())[:160] or "Otázka Staviteľa"


def dialog(db: Session, version_id: uuid.UUID) -> list[dict[str, Any]]:
    """DEV-547 — the agreement of the build as topics, oldest first: each a question, the cards, the Špecifikácia or
    the plan, with its rounds — what the Staviteľ said, what Poradca answered, how the round ended — and the colour the
    topic stands in. A round 1 starts a topic; the next rounds of the same phase and kind go on with it.

    DEV-553: ``seq`` is where the topic stands in the conversation — after the message its last round answers.
    DEV-554: each step in a sentence or two for the Manažér, its technical text apart (``*_detail``), and the topic's
    ``result`` in a sentence."""
    from backend.db.models.poradca import PoradcaMessage

    records = (
        db.execute(
            select(Agreement)
            .where(Agreement.version_id == version_id)
            .order_by(Agreement.created_at, Agreement.subject_seq)
        )
        .scalars()
        .all()
    )
    seqs = {record.subject_seq for record in records}
    messages = {
        int(m.seq): m
        for m in db.execute(
            select(PipelineMessage).where(PipelineMessage.version_id == version_id, PipelineMessage.seq.in_(seqs))
        ).scalars()
    }
    topics: list[dict[str, Any]] = []
    for record in records:
        said = messages.get(int(record.subject_seq))
        answer = db.get(PoradcaMessage, record.answer_message_id) if record.answer_message_id else None
        content = str(answer.content or "") if answer is not None else ""
        turn = {
            "round": record.round,
            "builder": _builder_words(said, record.kind, record.round),
            "builder_detail": _builder_detail(said, record.kind),
            "poradca": _poradca_words(content, record.kind) if content else "",
            "poradca_detail": technical(content) if content else "",
            "outcome": record.outcome,
            "reason": record.reason,
        }
        last = topics[-1] if topics else None
        going_on = (
            last is not None
            and record.round > 1
            and (last["stage"], last["kind"]) == (record.stage, record.kind)
            and last["rounds"][-1]["round"] == record.round - 1
        )
        if not going_on:
            last = {"kind": record.kind, "stage": record.stage, "title": _title(said, record.kind), "rounds": []}
            topics.append(last)
        last["rounds"].append(turn)
        last["status"] = TOPIC_STATUS[record.outcome]
        last["result"] = _result(record)
        last["seq"] = int(record.subject_seq)
    return topics
