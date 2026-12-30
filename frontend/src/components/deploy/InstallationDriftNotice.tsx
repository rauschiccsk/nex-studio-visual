/**
 * DEV-955 — the installation's card on the deploy page says how it differs from the version it runs, and offers to take
 * the version's settings.
 *
 * NEX Studio Visual 5.52.0 takes into a kept service what a new version changed in it, comparing the project between
 * the two versions. An installation raised before 5.52.0 may carry the old shape of a service under the new number, and
 * no later deploy sees it (NEX Archive on the UAT of ICC, DEV-951). The backend compares the installation itself with how
 * the cockpit writes the version it reports; this card says the difference in sentences — a variable by its name, never
 * its value — and „Prevziať nastavenie verzie…“ opens the preview. A hand-written installation shows nothing (that is
 * „Prevziať inštaláciu…“), a version without its tag in git one sentence and no action.
 */

import { useEffect, useState } from "react";

import { getInstallationDrift, type InstallationDrift } from "@/services/api/deploy";
import type { DeployResult } from "@/types/deploy";

import TakeVersionSettingsDialog from "./TakeVersionSettingsDialog";
import { fmtVer } from "./version";

interface Props {
  customerId: string;
  customerName: string;
  environment: string;
  /** The version the row says the installation runs and when it was last deployed — a change reads the card again. */
  version: string;
  lastDeployAt: string | null;
  /** May this user deploy here (the action is a deploy of the version the installation runs)? */
  canTake: boolean;
  /** DEV-1113 — why taking the settings cannot go now (a run of Tester UAT would be cut off); the button is greyed out
   *  with it. */
  closed?: string | null;
  onTaken: (result: DeployResult) => void;
}

/** @internal — exported for its test. */
export const COMPARE_FAILED = "Nastavenie inštalácie sa nepodarilo porovnať s jej verziou — skús Obnoviť.";

export default function InstallationDriftNotice({
  customerId,
  customerName,
  environment,
  version,
  lastDeployAt,
  canTake,
  closed = null,
  onTaken,
}: Props) {
  const [drift, setDrift] = useState<InstallationDrift | null>(null);
  const [failed, setFailed] = useState(false);
  const [previewing, setPreviewing] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setFailed(false);
    getInstallationDrift(customerId, environment).then(
      (found) => {
        if (!cancelled) setDrift(found);
      },
      () => {
        // The comparison is an extra on the card: its failure is said in a line and stops nothing else.
        if (!cancelled) {
          setDrift(null);
          setFailed(true);
        }
      },
    );
    return () => {
      cancelled = true;
    };
  }, [customerId, environment, version, lastDeployAt]);

  if (failed) {
    return <div className="mt-1 text-[11px] text-[var(--color-text-muted)]">{COMPARE_FAILED}</div>;
  }
  if (!drift?.compared) return null;
  if (drift.unreadable) {
    return <div className="mt-1 text-[11px] text-[var(--color-text-muted)]">{drift.unreadable}</div>;
  }
  if (drift.services.length === 0) return null;

  const shown = fmtVer(drift.version ?? version);
  return (
    <div className="mt-2 space-y-1 rounded-lg border border-[var(--color-state-warning-fg)]/40 bg-[var(--color-state-warning-bg)] p-2 text-[11px] text-[var(--color-state-warning-fg)]">
      <p>
        Inštalácia beží na verzii {shown}, no tieto služby má nastavené inak, než ich NEX Studio Visual pre túto verziu
        zapisuje:
      </p>
      <ul className="list-disc space-y-0.5 pl-4">
        {drift.services.map((s) => (
          <li key={s.service}>{s.said}</li>
        ))}
      </ul>
      {canTake && drift.can_take && (
        <button
          type="button"
          aria-haspopup="dialog"
          disabled={closed !== null}
          title={closed ?? undefined}
          onClick={() => setPreviewing(true)}
          className="mt-1 rounded-full border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-2 py-0.5 text-[11px] font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] transition-colors disabled:opacity-40"
        >
          Prevziať nastavenie verzie {shown}…
        </button>
      )}
      {canTake && drift.can_take && closed && <p className="text-[var(--color-text-muted)]">{closed}</p>}
      {canTake && !drift.can_take && drift.why_not && (
        <p className="text-[var(--color-text-muted)]">{drift.why_not}</p>
      )}
      {previewing && (
        <TakeVersionSettingsDialog
          customerId={customerId}
          customerName={customerName}
          environment={environment}
          drift={drift}
          onClose={() => setPreviewing(false)}
          onTaken={onTaken}
        />
      )}
    </div>
  );
}
