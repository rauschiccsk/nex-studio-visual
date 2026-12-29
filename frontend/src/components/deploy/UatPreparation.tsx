/**
 * DEV-749 / DEV-751 — how a card's test data come about, before its steps: the preparation on the screens and the
 * files of the version's test set, one click each; and, before the test, the overview of everything to prepare.
 *
 * 14.12.2026 NEX Inbox at MÁGERSTAV, change 10 of 71: the steps began with an invoice that did not exist, and only a
 * line of test data said how to make it — on no screen. 50 of the 71 cards needed data and none said how to get them;
 * the documents were made by hand outside the cockpit. The Director: „Postup musí byť systematický a vykonateľný.“ —
 * „Nevidím šancu, že takto Nazar by vedel samostatne niečo spraviť.“
 *
 * DEV-1075 — data no screen can make are prepared by a program of the test set, which Skúšač UAT has run before the
 * card; the card says so instead of „Návod nehovorí, ako údaje pripraviť“.
 */
import { useState } from "react";

import type { Change } from "@/lib/uatTesting";
import { downloadUatTestFile, downloadUatTestSet } from "@/services/api/deploy";

type VersionedChange = Change & { version: string };

const fileName = (path: string) => path.split("/").pop() ?? path;

/** DEV-1075 — what a person reads about the card's data program. */
const programSaid = (programs: string[]) =>
  `Údaje, ktoré obrazovky nevytvoria, pripraví program skúšobnej sady ${programs.map(fileName).join(", ")} — Skúšač UAT ho spustí sám pred kartou.`;

function useDownload() {
  const [error, setError] = useState<string | null>(null);
  const run = (download: () => Promise<void>) => {
    setError(null);
    download().catch((e: unknown) => setError(e instanceof Error ? e.message : "Súbor sa nepodarilo stiahnuť."));
  };
  return { error, run };
}

/** The preparation of one card — nothing when it needs none. */
export function CardPreparation({
  change,
  slug,
  version,
  className = "",
}: {
  change: Change;
  slug: string;
  version: string;
  className?: string;
}) {
  const { error, run } = useDownload();
  const preparation = change.preparation ?? [];
  const files = change.files ?? [];
  const programs = change.programs ?? [];
  if (!preparation.length && !files.length && !programs.length) return null;
  return (
    <section
      aria-label="Príprava"
      className={`${className} rounded-lg border border-[var(--color-border-default)] bg-[var(--color-surface-elevated)] px-3 py-2 text-sm text-[var(--color-text-primary)]`}
    >
      <p className="text-xs font-semibold text-[var(--color-text-secondary)]">Najprv priprav</p>
      {preparation.length > 0 && (
        <ol className="mt-1 list-[lower-alpha] space-y-0.5 pl-5">
          {preparation.map((step, i) => (
            <li key={i}>{step}</li>
          ))}
        </ol>
      )}
      {programs.length > 0 && <p className="mt-1">{programSaid(programs)}</p>}
      {files.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-2">
          {files.map((path) => (
            <button
              key={path}
              type="button"
              onClick={() => run(() => downloadUatTestFile(slug, version, path))}
              className="rounded border border-[var(--color-border-default)] px-2 py-1 text-xs font-medium hover:bg-[var(--color-surface-hover)]"
            >
              Stiahnuť {fileName(path)}
            </button>
          ))}
        </div>
      )}
      {error && (
        <p role="alert" className="mt-1 text-xs text-[var(--color-state-error-fg)]">
          {error}
        </p>
      )}
    </section>
  );
}

/** Before the test: every card that needs data, what and how, and each version's whole test set. */
export function PreparationOverview({ changes, slug }: { changes: VersionedChange[]; slug: string }) {
  const { error, run } = useDownload();
  const needing = changes
    .map((change, i) => ({ change, number: i + 1 }))
    .filter(
      ({ change }) => change.data || change.preparation?.length || change.files?.length || change.programs?.length,
    );
  if (!needing.length) return null;
  const sets = [...new Set(needing.filter(({ change }) => change.files?.length).map(({ change }) => change.version))];
  return (
    <details className="rounded-lg border border-[var(--color-border-default)] px-3 py-2 text-sm text-[var(--color-text-primary)]">
      <summary className="cursor-pointer text-xs font-semibold text-[var(--color-text-secondary)]">
        {`Príprava skúšky — údaje potrebuje ${needing.length} z ${changes.length} zmien`}
      </summary>
      {sets.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-2">
          {sets.map((version) => (
            <button
              key={version}
              type="button"
              onClick={() => run(() => downloadUatTestSet(slug, version))}
              className="rounded border border-[var(--color-border-default)] px-2 py-1 text-xs font-medium hover:bg-[var(--color-surface-hover)]"
            >
              {`Stiahnuť celú skúšobnú sadu verzie ${version}`}
            </button>
          ))}
        </div>
      )}
      <ol aria-label="Čo pripraviť" className="mt-2 space-y-1">
        {needing.map(({ change, number }) => (
          <li key={`${change.version}\u0000${change.title}`}>
            <span className="font-medium">{`${number}. ${change.title}`}</span>
            {change.data && <span className="text-[var(--color-text-secondary)]">{` — ${change.data}`}</span>}
            {(change.preparation?.length || change.files?.length || change.programs?.length) ? (
              <ul className="list-disc pl-5 text-xs text-[var(--color-text-secondary)]">
                {(change.preparation ?? []).map((step, i) => (
                  <li key={`p${i}`}>{step}</li>
                ))}
                {(change.files ?? []).map((path) => (
                  <li key={path}>{`súbor ${fileName(path)}`}</li>
                ))}
                {(change.programs ?? []).map((path) => (
                  <li key={`r${path}`}>{`program ${fileName(path)} — spustí ho Skúšač UAT`}</li>
                ))}
              </ul>
            ) : (
              <p className="pl-5 text-xs text-[var(--color-state-warning-fg)]">Návod nehovorí, ako údaje pripraviť.</p>
            )}
          </li>
        ))}
      </ol>
      {error && (
        <p role="alert" className="mt-1 text-xs text-[var(--color-state-error-fg)]">
          {error}
        </p>
      )}
    </details>
  );
}
