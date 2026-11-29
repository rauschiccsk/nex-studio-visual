// DEV-547 — the dialog of the Staviteľ and Poradca in Riadiace centrum, in the cockpit's colours.
// Director 29.11.2026: „Má to byť skutočne viditeľný dialóg - možno rozné farby by v tom pomohli. … ani nemusím
// prečítač presne text, ale už vidím, že rádovo aká bola zmena“ — „staviteľove otázky a argumentácie žltou farbou,
// odpovede Poradcu s modrou farbou, ak sa dohdonú výsledok zelenou farbou, ak sa nepodarilo dohodnúť červenou farbou …
// fialovú farbu, prosím vždy uviesť krátko aj príčinu prečo danú otázku musí schváliť Manažér. Nech je tam tlačídlo
// "Schváliť".“
//
// Above the decisions, a strip: the topic being talked over, a dot per word (yellow the Staviteľ, blue Poradca) and the
// colour it ended in, its last two words (not on a phone) and why the Manažér decides. „Celý dialóg“ opens a window
// with every topic — folded, how it went at a glance; opened, the words themselves. The strip stays one short band:
// the conversation and the decisions keep their room on any screen, and the approval of the Špecifikácia or the plan
// stays the one button of its own bar below — the window, which covers that bar, has it too.
import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, X } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import { getAgreementDialogApi, type AgreementTopic } from "@/services/api/agreement";
import { postPipelineActionApi, type PipelineActionName, type PipelineBoard } from "@/services/api/pipeline";
import { humanizeApiError, type HumanError } from "@/services/apiError";

/** How often the dialog asks again while Poradca answers. */
const DIALOG_POLL_MS = 3000;
/** How many topics the window shows before „staršie“. */
const SHOWN = 10;

type Status = AgreementTopic["status"];
type Tone = "stavitel" | "poradca" | "agreed" | "disagreed" | "manazer" | "cockpit";

/** The cockpit's palette — warning (yellow), info (blue), success (green), error (red), and the purple of the Overview. */
const BUBBLE: Record<Tone, string> = {
  stavitel: "border-[var(--color-state-warning-fg)]/30 bg-[var(--color-state-warning-bg)]",
  poradca: "border-[var(--color-state-info-fg)]/30 bg-[var(--color-state-info-bg)]",
  agreed: "border-[var(--color-state-success-fg)]/30 bg-[var(--color-state-success-bg)]",
  disagreed: "border-[var(--color-state-error-fg)]/30 bg-[var(--color-state-error-bg)]",
  manazer: "border-purple-600/30 bg-purple-600/10 text-purple-700 dark:text-purple-400",
  cockpit: "border-[var(--color-state-error-fg)]/30 bg-[var(--color-state-error-bg)]",
};
const DOT: Record<Tone, string> = {
  stavitel: "bg-[var(--color-state-warning-fg)]",
  poradca: "bg-[var(--color-state-info-fg)]",
  agreed: "bg-[var(--color-state-success-fg)]",
  disagreed: "bg-[var(--color-state-error-fg)]",
  manazer: "bg-purple-600",
  // DEV-549: a fault of the cockpit — red like a stop, drawn as a ring so it is not read as a disagreement
  cockpit: "bg-transparent ring-2 ring-inset ring-[var(--color-state-error-fg)]",
};
/** The colour of the end dot: a topic still on the way is the one speaking. */
const END: Record<Status, Tone> = {
  poradca: "poradca",
  stavitel: "stavitel",
  agreed: "agreed",
  manazer: "manazer",
  disagreed: "disagreed",
  cockpit: "cockpit",
};
const STATUS_WORDS: Record<Status, string> = {
  poradca: "Poradca odpovedá",
  stavitel: "Staviteľ zapracúva",
  agreed: "dohodnuté",
  manazer: "rozhoduje Manažér",
  disagreed: "nedohodli sa",
  cockpit: "chyba kokpitu — čaká na opravu",
};
const LEGEND: [Tone, string][] = [
  ["stavitel", "Staviteľ"],
  ["poradca", "Poradca"],
  ["agreed", "dohodnuté"],
  ["disagreed", "nedohodli sa"],
  ["manazer", "rozhoduje Manažér"],
  ["cockpit", "chyba kokpitu"],
];
/** The approval a topic of the Špecifikácia or the plan ends in — the action the board offers for it. */
const APPROVAL: Partial<Record<AgreementTopic["kind"], PipelineActionName>> = { spec: "approve_spec", plan: "schvalit" };
const APPROVE_BUTTON =
  "rounded bg-purple-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-purple-500 disabled:opacity-40 pointer-coarse:min-h-11";

function rounds(n: number): string {
  return n === 1 ? "1 kolo" : n < 5 ? `${n} kolá` : `${n} kôl`;
}

function topicsWord(n: number): string {
  return n === 1 ? "1 téma" : n < 5 ? `${n} témy` : `${n} tém`;
}

/** How a topic went, at a glance: a yellow and a blue dot per round, and the colour it ended in. */
function Dots({ topic }: { topic: AgreementTopic }) {
  return (
    <span className="flex shrink-0 items-center gap-0.5" aria-hidden="true" data-testid="dots">
      {topic.rounds.map((turn) => (
        <span key={turn.round} className="flex gap-0.5">
          <span className={`h-2 w-2 rounded-full ${DOT.stavitel}`} />
          {turn.poradca && <span className={`h-2 w-2 rounded-full ${DOT.poradca}`} />}
        </span>
      ))}
      <span className={`ml-1 h-2.5 w-2.5 rounded-full ${DOT[END[topic.status]]}`} />
    </span>
  );
}

function Bubble({ tone, who, children }: { tone: Tone; who: string; children: React.ReactNode }) {
  return (
    <div className={`rounded-lg border px-3 py-2 text-xs ${BUBBLE[tone]}`} data-tone={tone}>
      <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wider opacity-80">{who}</div>
      <div className="whitespace-pre-line break-words text-[var(--color-text-primary)]">{children}</div>
    </div>
  );
}

/** One word of the strip, on one line — the whole of it in the window. */
function Line({ tone, who, text }: { tone: Tone; who: string; text: string }) {
  return (
    <p
      className={`min-w-0 truncate rounded border px-2 py-1 text-xs text-[var(--color-text-primary)] ${BUBBLE[tone]}`}
      data-tone={tone}
      title={text}
    >
      <span className="font-semibold">{who}:</span> {text}
    </p>
  );
}

function poradcaWords(turn: AgreementTopic["rounds"][number]): string {
  return turn.poradca || (turn.outcome === "asking" ? "odpovedá…" : "—");
}

interface Props {
  board: PipelineBoard | null;
  versionId: string;
  onBoard: (board: PipelineBoard) => void;
}

export default function AgreementDialog({ board, versionId, onBoard }: Props) {
  const [topics, setTopics] = useState<AgreementTopic[]>([]);
  const [windowOpen, setWindowOpen] = useState(false);
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [all, setAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const seen = board?.recent_messages?.length ?? 0;

  const load = useCallback(async () => {
    try {
      const found = await getAgreementDialogApi(versionId);
      setTopics((before) => {
        if (found.length !== before.length) setOpen(new Set(found.length ? [found.length - 1] : []));
        return found;
      });
    } catch {
      // the dialog is a view of what happened — without it the conversation above still says it
    }
  }, [versionId]);

  useEffect(() => {
    void load();
  }, [load, seen]);

  const answering = topics.some((t) => t.status === "poradca");
  useEffect(() => {
    if (!answering) return;
    const timer = window.setInterval(() => void load(), DIALOG_POLL_MS);
    return () => window.clearInterval(timer);
  }, [answering, load]);

  useEffect(() => {
    if (!windowOpen) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setWindowOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [windowOpen]);

  async function approve(action: PipelineActionName) {
    setBusy(true);
    setError(null);
    try {
      onBoard(await postPipelineActionApi(versionId, { action, payload: {} }));
      setWindowOpen(false);
    } catch (e: unknown) {
      setError(humanizeApiError(e, "Schválenie zlyhalo"));
    } finally {
      setBusy(false);
    }
  }

  const latest = topics.at(-1);
  if (!latest) return null;
  const turn = latest.rounds.at(-1);
  const reasonOf = (topic: AgreementTopic) => topic.rounds[topic.rounds.length - 1]?.reason ?? "";
  const approvalOf = (topic: AgreementTopic, index: number): PipelineActionName | null => {
    const action = APPROVAL[topic.kind];
    return topic.status === "manazer" &&
      index === topics.length - 1 &&
      action !== undefined &&
      (board?.available_actions ?? []).includes(action)
      ? action
      : null;
  };
  const first = all ? 0 : Math.max(0, topics.length - SHOWN);

  return (
    <>
      <section
        aria-label="Dialóg Staviteľa a Poradcu"
        className="border-t border-[var(--color-border-default)] bg-[var(--color-surface)] px-4 py-2"
      >
        <div className="flex items-center gap-2">
          <Dots topic={latest} />
          <div className="min-w-0 flex-1">
            <h3 className="truncate text-xs font-medium text-[var(--color-text-primary)]">{latest.title}</h3>
            <p className="truncate text-[11px] text-[var(--color-text-muted)]">
              Dialóg Staviteľa a Poradcu · {rounds(latest.rounds.length)} · {STATUS_WORDS[latest.status]}
            </p>
          </div>
          <button
            type="button"
            aria-haspopup="dialog"
            onClick={() => setWindowOpen(true)}
            className="shrink-0 rounded border border-[var(--color-border-default)] px-2 py-1 text-[11px] font-medium text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] pointer-coarse:min-h-11"
          >
            Celý dialóg ({topicsWord(topics.length)})
          </button>
        </div>
        {turn && (
          <div className="mt-1.5 grid min-w-0 gap-1 max-md:hidden md:grid-cols-2">
            <Line tone="stavitel" who="Staviteľ" text={turn.builder || "—"} />
            <Line tone="poradca" who="Poradca" text={poradcaWords(turn)} />
          </div>
        )}
        {latest.status === "manazer" && (
          <p className={`mt-1.5 rounded border px-2 py-1 text-xs ${BUBBLE.manazer}`} data-tone="manazer">
            {reasonOf(latest)}
          </p>
        )}
        {latest.status === "disagreed" && (
          <p className={`mt-1.5 rounded border px-2 py-1 text-xs ${BUBBLE.disagreed}`} data-tone="disagreed">
            Nedohodli sa{reasonOf(latest) ? ` — ${reasonOf(latest)}` : ""}
          </p>
        )}
        {latest.status === "cockpit" && (
          <p className={`mt-1.5 rounded border px-2 py-1 text-xs ${BUBBLE.cockpit}`} data-tone="cockpit">
            {reasonOf(latest)}
          </p>
        )}
        {!windowOpen && <ErrorNote error={error} />}
      </section>

      {windowOpen && (
        <div
          className="fixed inset-0 z-50 flex bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="agreement-dialog-title"
        >
          <div className="m-auto flex max-h-full w-full max-w-3xl flex-col rounded-xl border border-[var(--color-border-default)] bg-[var(--color-canvas)] shadow-xl">
            <div className="flex items-center gap-2 border-b border-[var(--color-border-default)] px-4 py-3">
              <h3 id="agreement-dialog-title" className="min-w-0 flex-1 text-sm font-bold text-[var(--color-text-primary)]">
                Dialóg Staviteľa a Poradcu
              </h3>
              <button
                ref={closeRef}
                type="button"
                aria-label="Zavrieť"
                onClick={() => setWindowOpen(false)}
                className="rounded p-1 text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)] pointer-coarse:min-h-11 pointer-coarse:min-w-11"
              >
                <X className="mx-auto h-4 w-4" aria-hidden="true" />
              </button>
            </div>
            <ul className="flex flex-wrap gap-x-3 gap-y-1 px-4 pt-2 text-[11px] text-[var(--color-text-muted)]" aria-label="Farby">
              {LEGEND.map(([tone, words]) => (
                <li key={tone} className="flex items-center gap-1">
                  <span className={`h-2 w-2 rounded-full ${DOT[tone]}`} aria-hidden="true" />
                  {words}
                </li>
              ))}
            </ul>
            <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
              {first > 0 && (
                <button
                  type="button"
                  onClick={() => setAll(true)}
                  className="mb-2 text-[11px] text-primary-500 hover:underline pointer-coarse:min-h-11"
                >
                  Zobraziť staršie ({first})
                </button>
              )}
              <ol className="space-y-2">
                {topics.slice(first).map((topic, offset) => {
                  const index = first + offset;
                  const expanded = open.has(index);
                  const approval = approvalOf(topic, index);
                  return (
                    <li key={index} className="rounded-lg border border-[var(--color-border-default)]">
                      <button
                        type="button"
                        aria-expanded={expanded}
                        onClick={() =>
                          setOpen((was) => {
                            const next = new Set(was);
                            if (next.has(index)) next.delete(index);
                            else next.add(index);
                            return next;
                          })
                        }
                        className="flex w-full flex-wrap items-center gap-2 px-3 py-2 text-left pointer-coarse:min-h-11"
                      >
                        {expanded ? (
                          <ChevronDown className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        )}
                        <Dots topic={topic} />
                        <span className="min-w-0 flex-1 basis-40 truncate text-xs font-medium text-[var(--color-text-primary)]">
                          {topic.title}
                        </span>
                        <span className="shrink-0 text-[11px] text-[var(--color-text-muted)]">
                          {rounds(topic.rounds.length)} · {STATUS_WORDS[topic.status]}
                        </span>
                      </button>
                      {expanded && (
                        <div className="space-y-1.5 px-3 pb-3">
                          {topic.rounds.map((r) => (
                            <div key={r.round} className="space-y-1.5">
                              <Bubble tone="stavitel" who={`Staviteľ · kolo ${r.round}`}>
                                {r.builder || "—"}
                              </Bubble>
                              <Bubble tone="poradca" who="Poradca">
                                {poradcaWords(r)}
                              </Bubble>
                            </div>
                          ))}
                          {topic.status === "agreed" && (
                            <Bubble tone="agreed" who="Výsledok">
                              Dohodli sa.
                            </Bubble>
                          )}
                          {topic.status === "disagreed" && (
                            <Bubble tone="disagreed" who="Výsledok">
                              Nedohodli sa{reasonOf(topic) ? ` — ${reasonOf(topic)}` : ""}
                            </Bubble>
                          )}
                          {topic.status === "cockpit" && (
                            <Bubble tone="cockpit" who="Chyba kokpitu">
                              {reasonOf(topic)}
                            </Bubble>
                          )}
                          {topic.status === "manazer" && (
                            <div className={`rounded-lg border px-3 py-2 text-xs ${BUBBLE.manazer}`} data-tone="manazer">
                              <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wider">
                                Rozhoduje Manažér
                              </div>
                              <div>{reasonOf(topic)}</div>
                              {approval && (
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => void approve(approval)}
                                  className={`mt-2 ${APPROVE_BUTTON}`}
                                >
                                  Schváliť
                                </button>
                              )}
                            </div>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ol>
              <ErrorNote error={error} />
            </div>
          </div>
        </div>
      )}
    </>
  );
}
