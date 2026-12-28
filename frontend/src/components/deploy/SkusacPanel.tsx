// DEV-980 — Skúšač UAT on the UAT page: the Manažér starts it for the version in a customer's UAT, follows which card it
// tries, and reads each card's result with its evidence. 28.12.2026 the Director: „Skúšky UAT robíš ty … chcel by som
// aby sme to zabudovali do kokpitu … A každý projekt bude testovať sám seba“. Akceptovať stays the Manažér's.
import { useCallback, useEffect, useState } from "react";

import ErrorNote from "@/components/common/ErrorNote";
import { fetchBlob } from "@/services/api";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { getSkusacRun, skusacScreenshotPath, startSkusac, stopSkusac } from "@/services/api/skusac";
import { live, OUTCOME_LABELS, runSummary, SKUSAC_POLL_MS } from "@/lib/skusac";
import type { DeployMatrixRow, SkusacResult, SkusacRun } from "@/types/deploy";

interface Props {
  rows: DeployMatrixRow[];
  /** A UAT tester does not see Skúšač — which routes a tester may use is the Director's decision (DEV-769). */
  tester: boolean;
}

const BUTTON =
  "rounded-lg border px-3 py-1.5 text-xs font-medium disabled:opacity-50 border-[var(--color-border-default)] hover:bg-[var(--color-surface-hover)]";

const OUTCOME_TONE: Record<SkusacResult["outcome"], string> = {
  tested: "text-[var(--color-success-text,#15803d)]",
  broken: "text-[var(--color-danger-text,#b91c1c)]",
  human: "text-[var(--color-warning-text,#b45309)]",
  unfinished: "text-[var(--color-text-muted)]",
};

function Screenshot({ resultId }: { resultId: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => () => (url ? URL.revokeObjectURL(url) : undefined), [url]);
  if (url) return <img src={url} alt="Snímka obrazovky — dôkaz výsledku" className="mt-2 max-w-full rounded border" />;
  return (
    <>
      <button
        type="button"
        className="text-xs underline text-[var(--color-text-secondary)]"
        onClick={() =>
          fetchBlob(skusacScreenshotPath(resultId))
            .then((blob) => setUrl(URL.createObjectURL(blob)))
            .catch((e: Error) => setError(e.message))
        }
      >
        Ukázať snímku
      </button>
      {error && <span className="ml-2 text-xs text-[var(--color-text-muted)]">{error}</span>}
    </>
  );
}

function Result({ result }: { result: SkusacResult }) {
  return (
    <li className="border-t border-[var(--color-border-default)] py-2 first:border-t-0">
      <div className="flex flex-wrap items-baseline gap-2 text-sm">
        <span className={`text-xs font-semibold ${OUTCOME_TONE[result.outcome]}`}>
          {OUTCOME_LABELS[result.outcome]}
        </span>
        <span className="font-medium">{result.item}</span>
      </div>
      <p className="mt-1 text-xs text-[var(--color-text-secondary)]">{result.said}</p>
      {result.quote && (
        <p className="mt-1 text-xs italic text-[var(--color-text-muted)]">Na obrazovke: „{result.quote}“</p>
      )}
      {result.has_screenshot && <Screenshot resultId={result.id} />}
    </li>
  );
}

function Customer({ row }: { row: DeployMatrixRow }) {
  const version = row.uat_version!;
  const [run, setRun] = useState<SkusacRun | null>(null);
  const [error, setError] = useState<HumanError | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    () =>
      getSkusacRun(row.customer_id, version)
        .then((found) => setRun(found))
        .catch((e: unknown) => setError(humanizeApiError(e, "Beh Skúšača sa nepodarilo načítať"))),
    [row.customer_id, version],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const running = live(run);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void load(), SKUSAC_POLL_MS);
    return () => clearInterval(timer);
  }, [running, load]);

  async function act(what: () => Promise<SkusacRun>, phrase: string) {
    setBusy(true);
    setError(null);
    try {
      setRun(await what());
    } catch (e) {
      setError(humanizeApiError(e, phrase));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-lg border border-[var(--color-border-default)] p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm font-medium">
          {row.customer_name} · verzia {version}
        </div>
        {running && run ? (
          <button
            type="button"
            className={BUTTON}
            disabled={busy}
            onClick={() => void act(() => stopSkusac(run.id), "Skúšača sa nepodarilo zastaviť")}
          >
            Zastaviť Skúšača
          </button>
        ) : (
          <button
            type="button"
            className={BUTTON}
            disabled={busy}
            onClick={() => void act(() => startSkusac(row.customer_id, version), "Skúšača sa nepodarilo spustiť")}
          >
            {run ? "Spustiť Skúšača znova" : "Spustiť Skúšača"}
          </button>
        )}
      </div>
      {run && <p className="mt-2 text-xs text-[var(--color-text-secondary)]">{runSummary(run)}</p>}
      {run && running && run.steps.length > 0 && (
        <ul className="mt-1 text-[11px] text-[var(--color-text-muted)]">
          {run.steps.slice(-5).map((s, i) => (
            <li key={`${s.at}-${i}`}>
              {s.tool} {s.target}
            </li>
          ))}
        </ul>
      )}
      {run && run.results.length > 0 && (
        <ul className="mt-2">
          {run.results.map((r) => (
            <Result key={r.id} result={r} />
          ))}
        </ul>
      )}
      {error && <ErrorNote error={error} />}
    </div>
  );
}

export default function SkusacPanel({ rows, tester }: Props) {
  const deployed = rows.filter((r) => r.uat_version);
  if (tester || deployed.length === 0) return null;
  return (
    <section className="mt-6" aria-label="Skúšač UAT">
      <h2 className="text-base font-semibold">Skúšač UAT</h2>
      <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
        Skúšač vyskúša karty verzie v UAT zákazníka sám — v prehliadači, vlastnými kontami — a pri každej zapíše
        výsledok so snímkou. Akceptovať ostáva na Manažérovi.
      </p>
      <div className="mt-3 space-y-3">
        {deployed.map((row) => (
          <Customer key={row.customer_id} row={row} />
        ))}
      </div>
    </section>
  );
}
