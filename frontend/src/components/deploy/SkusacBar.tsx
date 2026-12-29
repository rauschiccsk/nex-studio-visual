// DEV-980 — Tester UAT for the version in a customer's UAT: the Manažér starts it, follows the card it tries and stops
// it. 28.12.2026 the Director: „Skúšky UAT robíš ty … chcel by som aby sme to zabudovali do kokpitu … A každý projekt
// bude testovať sám seba“. DEV-982 — what it found stands on the cards of the UAT page; this bar only runs it.
//
// DEV-1037 — while it runs, its steps in the same panel as „Živá aktivita agenta“ in Riadiace centrum, in human words.
// Director 29.12.2026: „tam kde beží práca agenta chcel by som aby vyzerala tak ako máme urobenú "ŽIVÚ KOMUNIKÁCIU"
// agenta v Riadiacom centre.“
import ErrorNote from "@/components/common/ErrorNote";
import PipelineActivityFeed from "@/components/cockpit/PipelineActivityFeed";
import type { SkusacControl } from "@/hooks/useSkusacRun";
import { activityOf, live, runSummary } from "@/lib/skusac";

const BUTTON =
  "rounded-lg border border-[var(--color-border-default)] px-3 py-1.5 text-xs font-medium hover:bg-[var(--color-surface-hover)] disabled:opacity-50";

/**
 * Start or stop, where the run stands, and while it runs the agent's latest steps in the live activity panel.
 * *numberOf* — a card's number on the UAT page (DEV-1039).
 */
export default function SkusacBar({
  control,
  numberOf,
}: {
  control: SkusacControl;
  numberOf?: (title: string) => number | undefined;
}) {
  const { run, error, busy, start, stop } = control;
  const running = live(run);
  return (
    <div aria-label="Tester UAT" role="group" className="rounded-lg border border-[var(--color-border-default)] p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[var(--color-text-secondary)]">
          <span className="font-semibold text-[var(--color-text-primary)]">Tester UAT</span>{" "}
          {run
            ? runSummary(run, numberOf)
            : "vyskúša karty v UAT zákazníka sám — v prehliadači, vlastnými kontami — a pri každej zapíše výsledok so snímkou."}
        </p>
        <button type="button" className={BUTTON} disabled={busy} onClick={running ? stop : start}>
          {running ? "Zastaviť Testera" : run ? "Spustiť Testera znova" : "Spustiť Testera"}
        </button>
      </div>
      {running && run && (
        <div className="mt-2 overflow-hidden rounded-md border border-[var(--color-border-default)]">
          <PipelineActivityFeed
            activity={activityOf(run, numberOf)}
            title="Živá aktivita Testera"
            starting="Tester štartuje…"
          />
        </div>
      )}
      {error && <ErrorNote error={error} />}
    </div>
  );
}
