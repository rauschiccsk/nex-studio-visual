// UpgradePicker — „Povýšenia knižníc“ on „Nová verzia“ (DEV-1367): every upgrade the project is offered, marked by the
// person as he marks the tickets — none is marked for him. Each says what it brings (DEV-1330) and whether the app has
// to add something to take it: that is what makes a marked upgrade a regular version.
//
// Director 02.01.2027: „Pri novej verzie ja označím čo všetko budem chcieť zaradiť do novej verzie systém analyzuje
// pridadené tikety a povýšenia a na základe toho sa rozhodne aká má byť verzia.“
import UpgradeReleaseNotes from "@/components/controlCenter/UpgradeReleaseNotes";
import type { ProposedUpgrade } from "@/lib/versionProposal";

interface Props {
  upgrades: ProposedUpgrade[];
  marked: string[];
  onMarkedChange: (marked: string[]) => void;
  disabled?: boolean;
}

const HINT =
  "Označ povýšenia, ktoré má verzia prevziať. Povýšenie, pri ktorom aplikácia nič nedopĺňa, sa zmestí aj do rýchlej " +
  "opravy; povýšenie, ktoré žiada doplnok v aplikácii, robí z verzie riadnu verziu.";
const UP_TO_DATE = "Knižnice projektu sú aktuálne — nie je čo povýšiť.";
const ADDS_WORK = "Aplikácia doplní — riadna verzia";
const ADDS_NOTHING = "Aplikácia nedopĺňa nič";

const badge = "rounded px-1.5 py-0.5 text-[10px]";

export default function UpgradePicker({ upgrades, marked, onMarkedChange, disabled }: Props) {
  function toggle(pkg: string, on: boolean) {
    onMarkedChange(on ? [...marked, pkg] : marked.filter((p) => p !== pkg));
  }

  return (
    <section aria-label="Povýšenia knižníc" className="space-y-2">
      <div>
        <div className="text-sm font-medium text-[var(--color-text-secondary)]">Povýšenia knižníc</div>
        {upgrades.length > 0 && <p className="text-[11px] text-[var(--color-text-muted)]">{HINT}</p>}
      </div>
      {upgrades.length === 0 ? (
        <p className="text-xs text-[var(--color-text-muted)]">{UP_TO_DATE}</p>
      ) : (
        <ul className="divide-y divide-[var(--color-border-default)] rounded-lg border border-[var(--color-border-default)]">
          {upgrades.map((u) => {
            const id = `offered-upgrade-${u.package}`;
            return (
              <li key={u.package} className="flex items-start gap-2 px-3 py-2">
                {/* A checkbox is touched through its label — 24 px under a finger (DEV-1102). */}
                <label className="mt-0.5 inline-flex shrink-0 items-center justify-center pointer-coarse:min-h-6 pointer-coarse:min-w-6">
                  <input
                    id={id}
                    type="checkbox"
                    aria-label={`Zaradiť povýšenie ${u.label} na ${u.target}`}
                    checked={marked.includes(u.package)}
                    disabled={disabled}
                    onChange={(e) => toggle(u.package, e.target.checked)}
                  />
                </label>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <label htmlFor={id} className="text-sm text-[var(--color-text-primary)]">
                      {u.label}: <span className="font-mono">{u.current}</span> →{" "}
                      <span className="font-mono">{u.target}</span>
                    </label>
                    <span
                      className={`${badge} ${
                        u.demands_app_work
                          ? "bg-[var(--color-state-warning-bg)] text-[var(--color-state-warning-fg)]"
                          : "bg-[var(--color-surface-hover)] text-[var(--color-text-secondary)]"
                      }`}
                    >
                      {u.demands_app_work ? ADDS_WORK : ADDS_NOTHING}
                    </span>
                  </div>
                  <p className="mt-0.5 text-xs text-[var(--color-text-muted)]">{u.reason}</p>
                  <details className="mt-1">
                    <summary className="cursor-pointer text-[11px] text-[var(--color-text-muted)]">Čo povýšenie prinesie</summary>
                    <div className="mt-1">
                      <UpgradeReleaseNotes changelog={u.changelog ?? []} summary={u.summary} />
                    </div>
                  </details>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
