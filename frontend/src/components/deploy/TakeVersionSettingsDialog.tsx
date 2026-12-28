/**
 * DEV-955 — „Prevziať nastavenie verzie…“: the preview of what changes in the installation, then the confirmation.
 *
 * An installation raised before NEX Studio Visual 5.52.0 may carry the old shape of a service under the new version
 * number (NEX Archive on the UAT of ICC, DEV-951). The deploy page says how it differs; this dialog says what taking it
 * changes — each service and item by name, a variable's value never — and takes it only on the Manažér's click. Taking
 * it is a deploy of the version the installation runs: it restarts as at a redeploy, and the record of the deploy says
 * what was taken.
 */

import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";

import {
  getDeployProgress,
  takeInstallationDrift,
  type DeployProgress,
  type InstallationDrift,
} from "@/services/api/deploy";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import ErrorNote from "@/components/common/ErrorNote";
import { DeployProgressPanel } from "@/components/deploy/DeployProgressPanel";
import { progressDescription } from "@/components/deploy/progressDescription";
import type { DeployResult } from "@/types/deploy";

import { fmtVer } from "./version";

interface Props {
  customerId: string;
  customerName: string;
  environment: string;
  drift: InstallationDrift;
  onClose: () => void;
  /** The deploy that took the difference has ended — green or red, the row says it. */
  onTaken: (result: DeployResult) => void;
}

/** @internal — exported for its test. */
export const KEPT_SENTENCE =
  "Premenná, ktorú inštalácia drží vo svojich nastaveniach, si ponechá jej vlastnú hodnotu — hodnota z projektu sa " +
  "k zákazníkovi nedostane. Ostatné nastavenie inštalácie, jej dáta a prihlasovacie údaje sa nezmenia.";

export default function TakeVersionSettingsDialog({
  customerId,
  customerName,
  environment,
  drift,
  onClose,
  onTaken,
}: Props) {
  const version = fmtVer(drift.version ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);
  // ICCINT-153 — while the deploy runs, the dialog says its step and time (the deploy's own bar and steps).
  const [progress, setProgress] = useState<DeployProgress | null>(null);

  useEffect(() => {
    if (!busy) return;
    let cancelled = false;
    const tick = () => {
      getDeployProgress(customerId, environment)
        .then((p) => {
          if (!cancelled) setProgress(p);
        })
        .catch(() => {
          /* the progress is an extra — its failure breaks nothing */
        });
    };
    tick();
    const timer = window.setInterval(tick, 2000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [busy, customerId, environment]);

  async function take() {
    if (!drift.fingerprint) return;
    setBusy(true);
    setError(null);
    try {
      const result = await takeInstallationDrift(customerId, { environment, fingerprint: drift.fingerprint });
      onTaken(result);
      onClose();
    } catch (err) {
      setError(humanizeApiError(err, "Prevzatie nastavenia zlyhalo"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex overflow-y-auto bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="take-version-settings-title"
    >
      <div className="m-auto w-full max-w-xl rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-5 shadow-xl">
        <h2 id="take-version-settings-title" className="text-sm font-semibold text-[var(--color-text-primary)]">
          Prevziať nastavenie verzie {version} —{" "}
          <span className="text-[var(--color-role-name,currentColor)]">{customerName}</span>
        </h2>
        <p className="mt-3 text-sm text-[var(--color-text-secondary)]">
          Do inštalácie sa zapíše, ako NEX Studio Visual nastavuje tieto služby vo verzii {version}:
        </p>
        <ul className="mt-2 list-disc space-y-0.5 pl-5 text-xs text-[var(--color-text-secondary)]">
          {drift.services.map((s) => (
            <li key={s.service}>{s.preview}</li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-[var(--color-text-muted)]">{KEPT_SENTENCE}</p>
        <p className="mt-2 text-xs text-[var(--color-text-secondary)]">
          {environment === "prod"
            ? `Potom sa inštalácia reštartuje ako pri nasadení verzie ${version} — ostrá aplikácia zákazníka bude chvíľu nedostupná.`
            : `Potom sa inštalácia reštartuje ako pri nasadení verzie ${version}.`}
        </p>

        <ErrorNote error={error} className="mt-3" />
        {busy && progress?.bezi && <DeployProgressPanel progress={progress} />}

        <div className="mt-5 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="rounded-lg border border-[var(--color-border-default)] px-3 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50 transition-colors"
          >
            Zrušiť
          </button>
          <button
            type="button"
            onClick={() => void take()}
            disabled={busy || !drift.fingerprint}
            className="flex items-center gap-1.5 rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500 disabled:cursor-not-allowed disabled:opacity-40 transition-colors"
          >
            {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {busy ? progressDescription(progress) : "Prevziať a reštartovať"}
          </button>
        </div>
      </div>
    </div>
  );
}
