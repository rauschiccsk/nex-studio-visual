// Live agent activity feed (F-007, CR-NS-018). Shown only while the agent is
// working — a streaming view of what the headless agent says and what NEX Studio Visual does, auto-scrolling.
// Ephemeral; not persisted.
//
// DEV-609: every step of the agent is shown, in the human words the backend gives it („spúšťa skúšky“, „prezerá kód“)
// — never the command (DEV-606 hid the steps and the panel stood still for whole turns: „…nič nevypisuje.“); a run of
// the same step is one line, „prezerá kód (×5)“.
//
// DEV-1037: the same panel follows Skúšač UAT on the UAT page — its *title* and *starting* say whose work it is. It
// scrolls itself to the newest line, never the page: on the UAT page the Manažér reads the cards below it.

import { useEffect, useRef } from "react";
import { Cog, FileText, Loader2, Wrench } from "lucide-react";

import type { ActivityLine } from "../../services/api/pipeline";
import { humanizeActivityLine } from "./humanizeActivityLine";

/** A line of the panel — what it is and its words. */
type FeedLine = Pick<ActivityLine, "kind" | "line">;

function KindIcon({ kind }: { kind: ActivityLine["kind"] }) {
  if (kind === "cockpit") return <Cog className="h-3 w-3 shrink-0 text-[var(--color-status-info)]" />;
  if (kind === "text") return <FileText className="h-3 w-3 shrink-0 text-[var(--color-text-muted)]" />;
  return <Wrench className="h-3 w-3 shrink-0 text-[var(--color-status-success)]" />;
}

/** DEV-609 — a run of the same step (same kind, same words) becomes one line with how many times. */
function runs(activity: FeedLine[]): { kind: ActivityLine["kind"]; text: string; times: number }[] {
  const out: { kind: ActivityLine["kind"]; text: string; times: number }[] = [];
  for (const a of activity) {
    // Sanitize once (strip leaked internal markers / raw JSON) — the run compares what is shown.
    const text = humanizeActivityLine(a.line);
    const last = out[out.length - 1];
    if (last && last.kind === a.kind && last.text === text) last.times += 1;
    else out.push({ kind: a.kind, text, times: 1 });
  }
  return out;
}

interface Props {
  activity: FeedLine[];
  /** DEV-1037 — whose work the panel follows; without it, the agent's or NEX Studio Visual's (DEV-551). */
  title?: string;
  /** DEV-1037 — what the panel says before the first step. */
  starting?: string;
}

function PipelineActivityFeed({ activity, title, starting = "Agent štartuje…" }: Props) {
  const boxRef = useRef<HTMLDivElement>(null);
  const shown = runs(activity);

  useEffect(() => {
    const box = boxRef.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [activity.length]);

  return (
    // Director observation #2 — a DELIBERATE consistent fixed cap (max-h-64 = 256px), NOT content-adaptive: the
    // panel is always the same size and scrolls (overflow-y-auto) once full, so it never "randomly truncates" at
    // different content sizes. The cap stays so a long feed can't squeeze the message thread above it.
    <div
      ref={boxRef}
      className="flex max-h-64 flex-col overflow-y-auto border-b border-[var(--color-border-default)] bg-[var(--color-surface-hover)] px-4 py-2">
      {/* Blue = working (CR-NS-028): this feed only renders while the agent is working, so its accent
          follows the "in_progress/working = blue" taxonomy — not emerald (which means done). */}
      <div className="mb-1 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-[var(--color-status-info)]">
        <Loader2 className="h-3 w-3 animate-spin" />
        {/* DEV-551: while the cockpit itself checks the app (no agent runs yet), the panel says whose work it is. */}
        {title ??
          (activity[activity.length - 1]?.kind === "cockpit" ? "Pracuje NEX Studio Visual" : "Živá aktivita agenta")}
      </div>
      {activity.length === 0 ? (
        <div className="text-[11px] text-[var(--color-text-muted)]">{starting}</div>
      ) : (
        <ul className="space-y-0.5">
          {shown.map((a, i) => (
            // items-start (not items-center): with a wrapping multi-row line, the leading icon tops the
            // first row instead of floating to the vertical middle of the block.
            <li key={i} className="flex items-start gap-1.5 font-mono text-[11px] text-[var(--color-text-secondary)]">
              <KindIcon kind={a.kind} />
              {/* whitespace-pre-wrap + break-words: the full line wraps across rows and is readable — the
                  panel keeps its fixed cap + vertical scroll (line-28 comment). No more one-row clip. */}
              <span className="whitespace-pre-wrap break-words">{a.times > 1 ? `${a.text} (×${a.times})` : a.text}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default PipelineActivityFeed;
