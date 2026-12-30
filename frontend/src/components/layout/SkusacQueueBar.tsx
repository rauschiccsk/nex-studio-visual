/**
 * DEV-1112 — how many runs of Tester UAT go and wait, in the top bar beside the limit of the subscription.
 *
 * The Director, 30.12.2026, while Tester UAT was started at 13 installations: „Na hornej lište kokpitu, kde máme
 * indikátor tokenov, chcem pridať ďalší indikátor na testerov. Tento indikátor bude vždy modrý. … Pri tom indikátore
 * malú ikonku, ktorý otvorí zoznam testov, tie ktoré už bežia a tie ktoré čakajú. V tomto zozname, aby som mohol meniť
 * poradie čakajúcich testov.“ — „Nie, poradie môže meniť len admin“.
 *
 * The bar fills with the runs going out of „Tester UAT — behy naraz“ (Nastavenia); the small icon opens the list. A run
 * of a project the person has no access to is only „beh iného projektu“ with its place — the server leaves it unnamed.
 * Only the admin gets the arrows that move a waiting run; the server refuses anyone else.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, ListOrdered } from "lucide-react";
import { SETTINGS } from "@/config/settings";
import { formatDateTime } from "@/utils/format";
import { countNoun } from "@/lib/slovakCount";
import { getSkusacQueue, reorderSkusacQueue } from "@/services/api/skusac";
import type { SkusacQueue, SkusacQueueRun } from "@/types/deploy";

const BLUE = "var(--color-status-info)";
const OTHER_PROJECT = "beh iného projektu";
const TITLE = "Tester UAT";

/** „NEX Inbox 2.5.1 — MÁGERSTAV s.r.o.“, or „beh iného projektu“. */
function what(run: SkusacQueueRun): string {
  if (!run.visible) return OTHER_PROJECT;
  return `${run.project_name} ${run.version_number} — ${run.customer_name}`;
}

function Going({ run }: { run: SkusacQueueRun }) {
  return (
    <li className="space-y-0.5" data-testid="skusac-queue-going">
      <div className="font-medium text-[var(--color-text-primary)]">{what(run)}</div>
      {run.visible && (
        <div className="text-[var(--color-text-muted)]">
          {[
            run.started_by && `spustil ${run.started_by}`,
            run.since && `od ${formatDateTime(run.since)}`,
            run.card ? `karta ${run.card} z ${run.cards}` : "pripravuje sa",
          ]
            .filter(Boolean)
            .join(" · ")}
        </div>
      )}
    </li>
  );
}

function Waiting({
  run,
  index,
  count,
  canReorder,
  busy,
  move,
}: {
  run: SkusacQueueRun;
  index: number;
  count: number;
  canReorder: boolean;
  busy: boolean;
  move: (index: number, by: -1 | 1) => void;
}) {
  return (
    <li className="flex items-start gap-2" data-testid="skusac-queue-waiting">
      <div className="min-w-0 flex-1 space-y-0.5">
        <div className="font-medium text-[var(--color-text-primary)]">
          {run.place}. {what(run)}
        </div>
        {run.waits_for && <div className="text-[var(--color-text-muted)]">{run.waits_for}</div>}
      </div>
      {canReorder && (
        <span className="flex shrink-0 gap-0.5">
          <button
            type="button"
            aria-label={`Posunúť vyššie: ${what(run)}`}
            title={index === 0 ? "Je prvý v rade." : "Posunúť vyššie"}
            disabled={busy || index === 0}
            onClick={() => move(index, -1)}
            className="rounded p-1 hover:bg-[var(--color-surface-hover)] disabled:opacity-40"
          >
            <ArrowUp size={14} />
          </button>
          <button
            type="button"
            aria-label={`Posunúť nižšie: ${what(run)}`}
            title={index === count - 1 ? "Je posledný v rade." : "Posunúť nižšie"}
            disabled={busy || index === count - 1}
            onClick={() => move(index, 1)}
            className="rounded p-1 hover:bg-[var(--color-surface-hover)] disabled:opacity-40"
          >
            <ArrowDown size={14} />
          </button>
        </span>
      )}
    </li>
  );
}

export default function SkusacQueueBar() {
  const [queue, setQueue] = useState<SkusacQueue | null>(null);
  const [open, setOpen] = useState(false);
  const [moving, setMoving] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const root = useRef<HTMLSpanElement>(null);

  const load = useCallback(() => {
    // A person the list is not for (a UAT tester's account) is refused — the indicator then stays away.
    getSkusacQueue().then(setQueue, () => setQueue(null));
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(load, SETTINGS.SKUSAC_QUEUE_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  if (queue === null) return null;
  const going = queue.going.length;
  const waiting = queue.waiting.length;

  const move = async (index: number, by: -1 | 1) => {
    // Only the admin moves runs, and the admin sees every run with its id.
    const order = queue.waiting.map((run) => run.id as string);
    order.splice(index + by, 0, ...order.splice(index, 1));
    setMoving(true);
    setNote(null);
    try {
      setQueue(await reorderSkusacQueue(order));
    } catch (error) {
      setNote(error instanceof Error ? error.message : "Poradie sa nepodarilo zmeniť.");
      load();
    } finally {
      setMoving(false);
    }
  };

  return (
    // Like the limit beside it, it gives way to the page's name: from a laptop on, with the bar and the words only on a
    // wide screen — a tablet keeps the room it had (layout.spec.ts).
    <span ref={root} className="relative hidden items-center lg:inline-flex" data-testid="skusac-queue">
      <span
        className="flex items-center gap-1.5 px-1.5 py-0.5 text-xs"
        title={`${TITLE} — behy teraz: ${going} z ${queue.runs_at_once}; v rade: ${waiting}`}
      >
        <span className="text-[var(--color-text-muted)]">{TITLE}</span>
        <span className="relative hidden h-2 w-32 rounded-full bg-[var(--color-surface-active)] 2xl:block">
          <span
            data-testid="skusac-queue-fill"
            className="absolute inset-y-0 left-0 rounded-full"
            style={{
              width: `${Math.min(100, (going / Math.max(1, queue.runs_at_once)) * 100)}%`,
              backgroundColor: BLUE,
            }}
          />
        </span>
        <span data-testid="skusac-queue-count" style={{ color: BLUE }} className="whitespace-nowrap">
          {going} z {queue.runs_at_once}
        </span>
        {waiting > 0 && (
          <span data-testid="skusac-queue-waiting-count" className="whitespace-nowrap text-[var(--color-text-muted)]">
            · {waiting}
            <span className="hidden 2xl:inline"> {countNoun(waiting, "čaká", "čakajú", "čaká")}</span>
          </span>
        )}
      </span>
      <button
        type="button"
        aria-label="Zoznam behov Testera UAT"
        aria-haspopup="dialog"
        aria-expanded={open}
        title="Zoznam behov Testera UAT"
        className="rounded p-1 text-[var(--color-text-muted)] hover:bg-[var(--color-surface-hover)]"
        onClick={() => setOpen((value) => !value)}
      >
        <ListOrdered size={14} />
      </button>
      {open && (
        <div
          role="dialog"
          aria-label="Behy Testera UAT"
          data-testid="skusac-queue-panel"
          className="absolute right-0 top-full z-50 mt-1 max-h-[70vh] w-80 space-y-3 overflow-y-auto rounded-md border border-[var(--color-border-default)] bg-[var(--color-surface-elevated)] p-3 text-xs text-[var(--color-text-secondary)] shadow-lg"
        >
          <div className="font-medium text-[var(--color-text-primary)]">Behy Testera UAT</div>
          {going === 0 && waiting === 0 && <div>Žiadny beh Testera UAT nebeží ani nečaká.</div>}
          {going > 0 && (
            <section className="space-y-1.5">
              <div className="font-medium">
                Bežia ({going} z {queue.runs_at_once})
              </div>
              <ul className="space-y-1.5">
                {queue.going.map((run, i) => (
                  <Going key={run.id ?? `other-${i}`} run={run} />
                ))}
              </ul>
            </section>
          )}
          {waiting > 0 && (
            <section className="space-y-1.5">
              <div className="font-medium">Čakajú v poradí ({waiting})</div>
              <ul className="space-y-1.5">
                {queue.waiting.map((run, i) => (
                  <Waiting
                    key={run.id ?? `other-${run.place}`}
                    run={run}
                    index={i}
                    count={waiting}
                    canReorder={queue.can_reorder}
                    busy={moving}
                    move={(index, by) => void move(index, by)}
                  />
                ))}
              </ul>
            </section>
          )}
          {note && (
            <div data-testid="skusac-queue-note" style={{ color: "var(--color-status-warning)" }}>
              {note}
            </div>
          )}
          <div className="text-[var(--color-text-muted)]">
            Naraz {countNoun(queue.runs_at_once, "beží", "bežia", "beží")} najviac {queue.runs_at_once} — Nastavenia →
            „Tester UAT — behy naraz“.
            {!queue.can_reorder && waiting > 1 && " Poradie čakajúcich mení admin."}
          </div>
        </div>
      )}
    </span>
  );
}
