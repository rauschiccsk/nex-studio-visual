/**
 * Rozpracované (DEV-537) — the person's projects in one strip above every screen, with a light for their state; one
 * click leads to the project's next step. The ones waiting on the person are counted whichever build the window shows.
 * 28.11.2026 the Director ran builds side by side under three accounts, because the cockpit showed one build and lit the
 * „čaká na teba“ dot for that one alone: „…kokpit bude schopný robiť vývoj paralelne. Chcel by som aby prepínanie medzi
 * vetvami bolo jednoduché prehľadné a intuitívne.“
 *
 * DEV-976 — each project once, at the one step its newest version stands at on its way to PROD; it leaves the strip
 * once that version runs on PROD. The server decides the step (``StripTab``); a change Sprievodca prepares for the
 * project before its version exists is the project's step while no build of it waits on the person. 28.12.2026 the
 * Director, NEX Manager 1.12.1 twice in the strip: „projekt nemôže mať súčasne niekoľko stavov, treba to prerobiť tak
 * aby bola absolútne jasné, že projekt v akom stave je, záložka projektu vždy bude zobrazený len raz a z horného
 * pásiku zmizne po nasadení do PROD.“
 *
 * DEV-1038 — no coloured dot: the icon of the step and beside it whose turn it is (an agent works — Tester UAT too —,
 * the person, someone else, stopped, paused), each saying itself in words on hover.
 *
 * DEV-1091 — the selected project's tab stands out at first sight: marked by the selected project (not the selected
 * version — a project picked with another of its versions marked nothing), filled with the accent colour with its words
 * white, and scrolled into view once per selection. 30.12.2026 the Director: „chcel by som aby vybraný projekt bol
 * zretelne farebne označený, to som už prosil aj predtým ale nie je to tak“.
 *
 * DEV-1090 — the person moves a project's tab: dragging it onto another tab (a bar shows where it falls) or Ctrl+Shift+
 * arrow on the tab picked by Tab (said to a screen reader); the order is kept for the account on the server, the same in
 * every window. A click opens the project, a drag does not. 30.12.2026 the Director: „…chcel by som aby bolo možné
 * drag-and-drp spôsobom presúvať projekty.“
 */
import ProjectBadge from "@/components/project/ProjectBadge";
import ProjectSigns from "@/components/project/ProjectSigns";
import { BellRing, Compass } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type DragEvent, type KeyboardEvent } from "react";
import { useNavigate } from "react-router-dom";

import { useOpenVersionCockpit } from "@/hooks/useOpenVersionCockpit";
import { listJourneysApi, type Journey } from "@/services/api/journeys";
import { getStandingApi, setStripOrderApi, type StripTab } from "@/services/api/standing";
import { MOVE_HINT, movedBy, movedSaid, movedTo, type DropAt } from "@/lib/stripOrder";
import { tabLine, tabStep, tabTurn, tabWaitsOnPerson } from "@/lib/stripTab";
import { rememberUatCustomer } from "@/lib/uatCustomerMemory";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useJourneyStore } from "@/store/journeyStore";
import { useStripStore } from "@/store/stripStore";

/** How often the strip asks where the projects stand — and at once when the window comes back to the front. */
const STRIP_POLL_MS = 15000;

const CHIP = "flex shrink-0 items-center gap-2 rounded-lg border px-3 py-1.5 text-left";
/** DEV-1091 — filled with the accent and ringed off the strip, in every theme; the ring takes no room, nothing moves. */
const CHIP_ACTIVE =
  "border-[var(--color-accent-primary)] bg-[var(--color-accent-primary)] ring-2 ring-[var(--color-accent-primary)] ring-offset-2 ring-offset-[var(--color-surface)]";
const CHIP_IDLE = "border-[var(--color-border-default)] bg-[var(--color-canvas)] hover:bg-[var(--color-surface-hover)]";
/**
 * DEV-996 — the tab's second line wraps into two lines at most, as wide as the project's name or 12rem, whichever is
 * wider — no tab stretched by a long sentence; the whole sentence is its title. 29.12.2026 the Director: „…zbytočne
 * máme roztiahnuté záložky, radšej dajme ten popis do dvoch riadkov aby som mal na obrazovke zobrazené čo najviac
 * projektov.“
 */
const CHIP_LINE = "line-clamp-2 w-48 min-w-full text-[11px]";

/** DEV-1091 — the words of a tab: white on the selected one's accent fill, the usual roles' colours on the others. */
const words = (selected: boolean, usual: string) => (selected ? "text-white" : usual);
const TITLE = "text-[var(--color-text-primary)]";
const NAME = "text-[var(--color-role-name,currentColor)]";
const VERSION = "text-[var(--color-role-version,currentColor)]";
/** DEV-1090 — the bar in the gap where a dragged tab falls: before or after the tab under the pointer; nothing moves. */
const DROP_MARK = {
  before: "shadow-[-6px_0_0_-1px_var(--color-accent-primary)]",
  after: "shadow-[6px_0_0_-1px_var(--color-accent-primary)]",
};
const MOVE_HINT_ID = "strip-move-hint";
const NOT_KEPT = "Poradie projektov sa nepodarilo uložiť — pás ukazuje uložené poradie.";

/** The journey's step as the strip says it. */
const journeyStep = (journey: Journey): string => journey.steps.find((step) => step.state === "current")?.label ?? "";

/** The tab's second line — two lines at most, the whole sentence on hover (DEV-996); white on the selected tab. */
function ChipLine({ text, selected }: { text: string; selected: boolean }) {
  return (
    <span className={`${CHIP_LINE} ${selected ? "text-white" : "text-[var(--color-text-secondary)]"}`} title={text}>
      {text}
    </span>
  );
}

export default function OpenVersionsStrip() {
  const [tabs, setTabs] = useState<StripTab[]>([]);
  // DEV-538: Sprievodca's journeys that are no version yet (an idea, a change before its new version).
  const [journeys, setJourneys] = useState<Journey[]>([]);
  const selectedSlug = useActiveContextStore((s) => s.selectedProject?.slug ?? null);
  const setSelectedProject = useActiveContextStore((s) => s.setSelectedProject);
  const activeJourney = useJourneyStore((s) => s.activeId);
  const follow = useJourneyStore((s) => s.follow);
  const openVersion = useOpenVersionCockpit();
  const navigate = useNavigate();
  // DEV-1091: the selected tab and the selection it was last scrolled into view for — once per selection, so a poll
  // never pulls the strip back from where the person scrolled it.
  const selectedChip = useRef<HTMLButtonElement | null>(null);
  const scrolledFor = useRef<string | null>(null);
  // DEV-1090: the tab dragged and where it would fall; a click the browser may send right after a drag; what a screen
  // reader is told; a save that failed. A tab moved by keys keeps the focus — React gives it back after the move.
  const [dragged, setDragged] = useState<string | null>(null);
  const [dropAt, setDropAt] = useState<DropAt | null>(null);
  const justDragged = useRef(false);
  const [said, setSaid] = useState("");
  const [notKept, setNotKept] = useState(false);
  // An answer asked for before the person's last move is older than the move — it must not put the strip back.
  const moves = useRef(0);

  const read = useCallback(() => {
    const asked = moves.current;
    getStandingApi()
      // DEV-699: in the order the versions were founded, DEV-1090: or as the person moved them — the server sorts.
      .then((standing) => {
        if (moves.current === asked) setTabs(standing.strip ?? []);
      })
      .catch(() => undefined);
    listJourneysApi()
      .then(setJourneys)
      .catch(() => undefined);
  }, []);

  // DEV-1100 — Riadiace centrum says where the project stands from the tabs the strip shows, not from a second question.
  useEffect(() => {
    useStripStore.setState({ tabs });
  }, [tabs]);
  useEffect(() => () => useStripStore.setState({ tabs: [] }), []);
  // DEV-1100 — a change the person made on the server can move a project to another step: read anew at once.
  const changes = useStripStore((s) => s.changes);
  const seenChanges = useRef(changes);
  useEffect(() => {
    if (changes === seenChanges.current) return;
    seenChanges.current = changes;
    read();
  }, [changes, read]);

  useEffect(() => {
    read();
    const timer = window.setInterval(read, STRIP_POLL_MS);
    window.addEventListener("focus", read);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", read);
    };
  }, [read]);

  const openJourney = (journey: Journey) => {
    follow(journey);
    const target = journey.target;
    if (!target) return;
    if (target.project_slug && target.project_name) setSelectedProject({ slug: target.project_slug, name: target.project_name });
    navigate(target.path);
  };
  const openTab = (tab: StripTab) => {
    const project = { slug: tab.project_slug, name: tab.project_name };
    if (tab.step === "build") {
      const journey = journeys.find((j) => j.version_id === tab.version_id);
      if (journey) follow(journey);
      void openVersion(tab.version_id, project);
      return;
    }
    setSelectedProject(project);
    // DEV-694: one customer's test — the UAT page shows that customer's cards (DEV-982).
    if (tab.customer_id) rememberUatCustomer(tab.project_slug, tab.customer_id);
    navigate(tab.step === "prod_deploy" ? "/prod" : "/uat");
  };

  /** DEV-1090 — show the strip in the person's new order at once and keep it for the account. */
  const keep = (order: StripTab[]) => {
    moves.current += 1;
    setTabs(order);
    setNotKept(false);
    setStripOrderApi(order.map((tab) => tab.project_id))
      .then((answer) => {
        moves.current += 1;
        setTabs(answer);
      })
      .catch(() => {
        moves.current += 1;
        setNotKept(true);
        read();
      });
  };

  const endDrag = () => {
    setDragged(null);
    setDropAt(null);
    window.setTimeout(() => {
      justDragged.current = false;
    }, 0);
  };

  /** What makes a project's tab movable — by the mouse and by Ctrl+Shift+arrow. */
  const movable = (tab: StripTab) => ({
    draggable: true,
    "aria-describedby": MOVE_HINT_ID,
    onDragStart: (event: DragEvent<HTMLButtonElement>) => {
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", tab.project_id);
      justDragged.current = true;
      setDragged(tab.project_id);
    },
    onDragOver: (event: DragEvent<HTMLButtonElement>) => {
      if (!dragged || dragged === tab.project_id) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      const box = event.currentTarget.getBoundingClientRect();
      const after = event.clientX > box.left + box.width / 2;
      if (dropAt?.projectId !== tab.project_id || dropAt.after !== after) setDropAt({ projectId: tab.project_id, after });
    },
    onDrop: (event: DragEvent<HTMLButtonElement>) => {
      event.preventDefault();
      if (dragged && dropAt) {
        const order = movedTo(tabs, dragged, dropAt);
        if (order !== tabs) keep(order);
      }
      endDrag();
    },
    onDragEnd: endDrag,
    onKeyDown: (event: KeyboardEvent<HTMLButtonElement>) => {
      if (!event.ctrlKey || !event.shiftKey || (event.key !== "ArrowLeft" && event.key !== "ArrowRight")) return;
      event.preventDefault();
      const order = movedBy(tabs, tab.project_id, event.key === "ArrowLeft" ? -1 : 1);
      if (!order) return;
      setSaid(movedSaid(order, tab.project_id));
      keep(order);
    },
  });

  const dropMark = (tab: StripTab) =>
    dropAt?.projectId === tab.project_id ? ` ${DROP_MARK[dropAt.after ? "after" : "before"]}` : "";
  const draggedLook = (tab: StripTab) => (dragged === tab.project_id ? " opacity-50" : "");

  useEffect(() => {
    const chip = selectedChip.current;
    if (!chip) {
      scrolledFor.current = null;
      return;
    }
    if (scrolledFor.current === selectedSlug) return;
    chip.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    scrolledFor.current = selectedSlug;
  }, [selectedSlug, tabs, journeys]);

  const early = journeys.filter((journey) => !journey.version_id);
  /** A change Sprievodca prepares for the project — its step, unless a build of it waits on the person. */
  const preparing = (tab: StripTab) =>
    tabWaitsOnPerson(tab) ? undefined : early.find((journey) => journey.project_id === tab.project_id);
  const alone = early.filter((journey) => !journey.project_id || !tabs.some((tab) => tab.project_id === journey.project_id));

  if (tabs.length === 0 && alone.length === 0) return null;
  const waiting = tabs.filter(tabWaitsOnPerson).length;
  const isSelected = (tab: StripTab) => selectedSlug !== null && tab.project_slug === selectedSlug;
  /** A journey of no project in the strip is marked while followed — unless the selected project's tab is marked. */
  const projectMarked = tabs.some(isSelected);
  const chipRef = (selected: boolean) =>
    selected
      ? (el: HTMLButtonElement | null) => {
          selectedChip.current = el;
        }
      : undefined;

  const journeyChip = (journey: Journey, tab?: StripTab) => {
    const selected = tab ? isSelected(tab) : !projectMarked && activeJourney === journey.id;
    return (
    <button
      key={tab ? tab.project_id : journey.id}
      ref={chipRef(selected)}
      type="button"
      aria-current={selected ? "true" : undefined}
      onClick={() => !justDragged.current && openJourney(journey)}
      {...(tab ? movable(tab) : {})}
      className={`${CHIP} border-dashed ${selected ? CHIP_ACTIVE : CHIP_IDLE}${tab ? dropMark(tab) + draggedLook(tab) : ""}`}
    >
      <span
        role="img"
        aria-label="Sprievodca pripravuje"
        title="Sprievodca pripravuje"
        className={`shrink-0 ${words(selected, "text-[var(--color-text-muted)]")}`}
      >
        <Compass className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
      <span className="flex flex-col leading-tight">
        <span className={`whitespace-nowrap text-xs font-semibold ${words(selected, TITLE)}`}>
          {tab ? (
            <>
              <ProjectBadge slug={tab.project_slug} name={tab.project_name} size="xs" className="mr-1 align-middle" />
              <span className={words(selected, NAME)}>{tab.project_name}</span>
            </>
          ) : (
            journey.title
          )}
        </span>
        <ChipLine
          text={tab ? `Sprievodca · ${journeyStep(journey)}` : `${journeyStep(journey)} · rozpracovaný`}
          selected={selected}
        />
      </span>
    </button>
    );
  };

  return (
    <nav
      aria-label="Rozpracované verzie"
      data-scroll-x
      className="sticky top-0 z-20 flex items-center gap-2 overflow-x-auto border-b border-[var(--color-border-default)] bg-[var(--color-surface)] px-4 py-2"
    >
      {/* DEV-996: no heading „Rozpracované“ — „…už každý pochopil čo sú tie záložky takže zbytočne berie miesto.“ */}
      {tabs.map((tab) => {
        const journey = preparing(tab);
        if (journey) return journeyChip(journey, tab);
        const selected = isSelected(tab);
        const turn = tabTurn(tab);
        return (
          <button
            key={tab.project_id}
            ref={chipRef(selected)}
            type="button"
            aria-current={selected ? "true" : undefined}
            onClick={() => !justDragged.current && openTab(tab)}
            {...movable(tab)}
            className={`${CHIP} ${tab.step === "build" ? "" : "border-dashed "}${selected ? CHIP_ACTIVE : CHIP_IDLE}${dropMark(tab)}${draggedLook(tab)}`}
          >
            <ProjectSigns step={tabStep(tab)} turn={turn.turn} turnLabel={turn.label} />
            <span className="flex flex-col leading-tight">
              <span className={`whitespace-nowrap text-xs font-semibold ${words(selected, TITLE)}`}>
                <ProjectBadge slug={tab.project_slug} name={tab.project_name} size="xs" className="mr-1 align-middle" />
                <span className={words(selected, NAME)}>{tab.project_name}</span>{" "}
                <span className={words(selected, VERSION)}>{tab.version_number}</span>
              </span>
              <ChipLine text={tabLine(tab)} selected={selected} />
            </span>
          </button>
        );
      })}
      {alone.map((journey) => journeyChip(journey))}
      <span id={MOVE_HINT_ID} className="sr-only">
        {MOVE_HINT}
      </span>
      <span aria-live="polite" className="sr-only">
        {said}
      </span>
      {notKept && (
        <span role="alert" className="shrink-0 text-xs text-[var(--color-state-error-fg)]">
          {NOT_KEPT}
        </span>
      )}
      <span className="flex-1" />
      {waiting > 0 && (
        <span
          role="status"
          className="flex shrink-0 items-center gap-1.5 rounded-full bg-[var(--color-state-warning-bg)] px-2.5 py-1 text-xs font-semibold text-[var(--color-state-warning-fg)]"
        >
          <BellRing className="h-3.5 w-3.5 text-[var(--color-status-warning)]" aria-hidden="true" />
          {waiting} čaká na teba
        </span>
      )}
    </nav>
  );
}
