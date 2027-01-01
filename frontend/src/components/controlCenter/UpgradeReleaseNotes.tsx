// DEV-1330 — what an upgrade of nex-app-kit or nex-shared brings, said to the Manažér: for each release its sentences
// for him, whether it changes how the app behaves and what the app adds; the technical text is folded away under
// „Podrobnosti pre vývojára“. Director 01.01.2027: „popis povýšenia ani pre mňa nie je pochopiteľný, hoci som autor
// systému.“ One component for the upgrade offers (LibraryUpgradePrompt) and the proposal of a new version (DEV-1329).
import type { ChangelogEntry, UpgradeSummary } from "@/services/api/projects";

/** Said for a release that opens without the three lines for the Manažér (older releases). */
export const NOT_DESCRIBED = "Knižnica túto verziu pre Manažéra neopísala — nižšie je jej technický záznam.";

const BEHAVIOUR: Record<ChangelogEntry["changes_behavior"], string> = {
  yes: "áno",
  no: "nie",
  unknown: "neuvedené",
};

function Release({ entry }: { entry: ChangelogEntry }) {
  const described = entry.manager != null;
  return (
    <div className="text-[13px]">
      <span className="font-mono text-xs text-[var(--color-role-version,var(--color-text-secondary))]">v{entry.version}</span>
      {described ? (
        <>
          <p className="mt-0.5 text-[var(--color-text-primary)]">{entry.manager}</p>
          <p className="mt-0.5 text-[12px] text-[var(--color-text-secondary)]">
            Mení správanie: {BEHAVIOUR[entry.changes_behavior]} · Aplikácia doplní: {entry.app_adds ?? "nič"}
          </p>
          {entry.technical && (
            <details className="mt-1">
              <summary className="cursor-pointer text-[11px] text-[var(--color-text-muted)]">Podrobnosti pre vývojára</summary>
              <div className="mt-1 whitespace-pre-wrap text-[12px] text-[var(--color-text-secondary)]">{entry.technical}</div>
            </details>
          )}
        </>
      ) : (
        <>
          <p className="mt-0.5 text-[12px] text-[var(--color-state-warning-fg)]">{NOT_DESCRIBED}</p>
          <div className="mt-0.5 whitespace-pre-wrap text-[12px] text-[var(--color-text-secondary)]">{entry.technical || entry.body}</div>
        </>
      )}
    </div>
  );
}

/** The whole upgrade in two lines — whether it changes behaviour (a release that does not say counts as one that
 *  does) and what the app adds — then each release, newest first. */
export default function UpgradeReleaseNotes({
  changelog,
  summary,
}: {
  changelog: ChangelogEntry[];
  summary?: UpgradeSummary;
}) {
  const adds = summary?.app_adds ?? [];
  return (
    <div className="space-y-2">
      {summary && (
        <div className="rounded-md border border-[var(--color-border-default)] bg-[var(--color-canvas)] px-3 py-2 text-[12px] text-[var(--color-text-primary)]">
          <p>
            Mení správanie aplikácie: <strong>{summary.changes_behavior ? "áno" : "nie"}</strong>
            {summary.changes_behavior && (summary.undescribed ?? []).length > 0 && (
              <span className="text-[var(--color-text-muted)]"> — niektorá verzia to neuvádza, preto áno</span>
            )}
          </p>
          <p>Aplikácia doplní: {adds.length ? adds.map((a) => a.text).join("; ") : "nič"}</p>
        </div>
      )}
      {changelog.map((entry) => (
        <Release key={entry.version} entry={entry} />
      ))}
    </div>
  );
}
