// ContinueAfterFixBar — the way out of a NEX Studio bug (ICCINT-13). A build that escalated a bug in NEX
// Studio ITSELF sits blocked behind ReportAgainBar ("our technical team is on it"). Once the team has
// actually fixed it they release the build from the host, and it lands back here: settled, waiting for the
// Manažér, with ONE thing to do. This bar is that one thing.
//
// Why a separate bar rather than the TaskPlanRail resume rung, which fires the same `pokracovat` verb: that
// rung says "Pokračovať v stavbe" and lives in the task-plan rail, which is a lie in two ways here — the
// build may have stopped in Príprava (no plan, no build), and it was not the manager who paused it. The
// words are the whole value: he needs to know that the thing that broke has been repaired, what was repaired,
// and that pressing this carries on where the work stopped. The rail's rung hides itself while this is up
// (TaskPlanRail reads the same flag), so the screen carries exactly ONE resume button.
//
// Honest-by-construction, like every riadiace bar: renders NOTHING unless the backend BOTH offers
// `pokracovat` right now AND says this build is waiting after a fix.

import { useMemo, useState } from "react";
import { Play, Wrench } from "lucide-react";

import { postPipelineActionApi, type PipelineBoard } from "@/services/api/pipeline";
import { actionLabel } from "@/components/controlCenter/actionLabel";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import ErrorNote from "@/components/common/ErrorNote";

interface Props {
  board: PipelineBoard | null;
  versionId: string;
  /** Replace the live board with the fresh one the action returns (setBoard from usePipelineWs). */
  onBoard: (board: PipelineBoard) => void;
}

// Why the technical team released the build — the newest `dedo_unblock` message on the feed. Shown verbatim:
// it is the manager's only account of why his build may go on (DEV-884: a release is not always a repair, so the
// bar never claims one — the reason says whether anything was fixed), and paraphrasing it here would drop the one
// fact he cannot get anywhere else. `null` when that message is not in the recent tail.
function fixNote(board: PipelineBoard | null): string | null {
  const msgs = board?.recent_messages ?? [];
  let latest: (typeof msgs)[number] | null = null;
  for (const m of msgs) {
    if (m.payload?.dedo_unblock === true && (!latest || m.seq > latest.seq)) latest = m;
  }
  const text = (latest?.content ?? "").trim();
  return text || null;
}

export default function ContinueAfterFixBar({ board, versionId, onBoard }: Props) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);
  const note = useMemo(() => fixNote(board), [board]);

  // Honest-by-construction gate. BOTH conditions: the flag alone could survive a board the backend has since
  // moved on from, and `pokracovat` alone is also the ordinary paused-build resume (which the rail owns).
  const offered = !!board?.available_actions?.includes("pokracovat");
  // ICCINT-126 — druhý dôvod, prečo tento pruh patrí na obrazovku. Manažér na rozhodovacej karte zvolil
  // „Usmerniť opravu“ a napísal pokyn; oprava je pripravená a čaká na jedno kliknutie. Dovtedy to bolo
  // vidieť len na ZMENENOM TEXTE TLAČIDLA nad plánom úloh — teda presne na tom, čo oko prehliadne, lebo
  // tlačidlo tam bolo aj predtým. Director 14.09.2026: „Spravil som všetko podľa tvojho pokynu a
  // nezbadal som, že tlačidlo zmenilo text.“ Stavba stála a nikto nevedel prečo.
  //
  // Raz sme už usúdili, že tlačidlo v bočnej lište na oznámenie „čakám na teba“ nestačí, a postavili
  // naň tento pruh (ICCINT-13). Tu je ten istý záver, len pre druhú cestu k tomu istému stavu.
  const poOprave = !!board?.state?.resume_after_framework_fix;
  // DEV-204 — tretí dôvod: kokpit sa reštartoval počas práce a fázu prerušil. Záchrana po reštarte napísala
  // „Pokračuj“, no tlačidlo bolo len v pozastavenom Programovaní — NEX Inbox 1.10.2 vo Verifikácii nemal ako
  // pokračovať (23.10.2026, Director: „Nemám tam možnosť Pokračovať“).
  const poRestarte = !!board?.state?.resume_after_restart;
  const poPokyne = board?.state?.status === "paused" && board?.state?.pause_reason === "fix_ready";
  if (!offered || (!poOprave && !poRestarte && !poPokyne)) return null;

  async function submit() {
    setError(null);
    setSubmitting(true);
    try {
      const nextBoard = await postPipelineActionApi(versionId, { action: "pokracovat" });
      onBoard(nextBoard);
    } catch (err: unknown) {
      setError(humanizeApiError(err, "Pokračovanie zlyhalo"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="border-t border-[var(--color-border-default)] bg-[var(--color-surface)]">
      {/* Plain-Slovak headline — the repair, not the machinery. Green: the red block above is resolved. */}
      <div className="flex items-center gap-2 border-l-4 border-l-[var(--color-status-success)] bg-[var(--color-state-success-bg)] px-4 py-2.5 text-sm font-semibold text-[var(--color-state-success-fg)]">
        <Wrench className="h-4 w-4 flex-shrink-0" aria-hidden="true" />
        <span>
          {poOprave
            ? "Technický tím stavbu uvoľnil — stavba môže pokračovať"
            : poRestarte
              ? "NEX Studio Visual sa počas práce reštartovalo — stavba môže pokračovať"
              : "Stavba čaká na teba — oprava podľa tvojho pokynu je pripravená"}
        </span>
      </div>

      <div className="flex flex-col gap-2 px-4 py-3">
        <p className="text-xs text-[var(--color-text-muted)]">
          {poOprave
            ? "Náš technický tím preveril, na čom sa stavba zastavila, a uvoľnil ju. Keď stlačíš „Pokračovať“, Staviteľ nadviaže tam, kde prestal — nič sa nezačína odznova."
            : poRestarte
              ? "Reštart NEX Studio Visual prerušil prácu na tejto verzii. Keď stlačíš „Pokračovať“, prerušená fáza sa spustí znova; čo už je v kóde zapísané, ostáva."
              : "Tvoj pokyn je zapísaný a oprava pripravená. Zámerne sa nespustila sama — máš možnosť si pokyn ešte pozrieť. Kým nestlačíš „Pokračovať“, stavba stojí."}
        </p>
        {poOprave && note && (
          <p className="rounded border border-[var(--color-border-default)] bg-[var(--color-surface-hover)] px-2 py-1 text-xs text-[var(--color-text-secondary)]">
            Dôvod uvoľnenia: {note}
          </p>
        )}
        <div className="flex items-center justify-end">
          <button
            type="button"
            onClick={submit}
            disabled={submitting}
            className="flex shrink-0 items-center gap-1.5 rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-medium text-white transition-colors hover:bg-primary-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {submitting ? "Pokračujem…" : actionLabel(board, "pokracovat")}
          </button>
        </div>
        <ErrorNote error={error} />
      </div>
    </div>
  );
}
