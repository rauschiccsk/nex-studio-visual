/**
 * Prevziať ručne písanú inštaláciu — z kokpitu, nie z terminálu (ICCINT-102).
 *
 * **Čo tomu predchádzalo.** Keď NEX Studio nájde v cieľovom priečinku nasadenie, ktoré samo
 * nevygenerovalo, odmietne doň zapisovať. Poistka je správna — na ANDROSe je trinásť ručne písaných
 * inštalácií vrátane ostrej pošty MÁGERSTAVU a spoločného Traefiku. Jediná cesta ďalej však viedla
 * cez terminál, a Director 10.09.2026 povedal jasne: *„Také terminálové príkazy nie sú pre mňa
 * riešenie.“* Ekosystém má zvládnuť celý priebeh vrátane nasadenia.
 *
 * **Čo tento dialóg robí inak než ten príkaz.** Terminálový `--dry-run` ukázal, čo sa prepíše, len
 * tomu, kto vie napísať príkaz — a po samotnom prevzatí nezostala v produkte žiadna stopa. Tu:
 *
 * 1. **najprv ukáž, potom rob** — vidno priečinok, čo sa odloží, čoho sa to nedotkne a **čo z toho
 *    priečinka práve beží**;
 * 2. **odpísať frázu**, nie kliknúť — omylom sa to stať nedá;
 * 3. ručné súbory sa **odložia**, nie zmažú — dôkaz zostáva a krok je vratný;
 * 4. zapíše sa **kto, kedy a čo** prevzal;
 * 5. **tajomstvá sa zachovajú** — databáza v tom priečinku beží so starým heslom.
 *
 * ⚠️ Tlačidlo „Nasadiť“ túto možnosť nemá a nedostane ju. Prevzatie je oddelené rozhodnutie
 * s vlastnou obrazovkou; poistka nad bežným nasadením zostáva nedotknutá.
 */

import { useEffect, useState } from "react";
import { AlertTriangle, Loader2 } from "lucide-react";

import {
  getAdoptionPreview,
  adoptInstance,
  getDeployProgress,
  type AdoptionPreview,
  type DeployProgress,
} from "@/services/api/deploy";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import ErrorNote from "@/components/common/ErrorNote";
import { progressDescription } from "@/components/deploy/progressDescription";
import { DeployProgressPanel } from "@/components/deploy/DeployProgressPanel";

interface Props {
  customerId: string;
  customerName: string;
  environment: string;
  versionNumber: string;
  onClose: () => void;
  /** DEV-651 — the sentence for the row and whether the deploy behind the adoption succeeded (green or red). */
  onAdopted: (message: string, ok: boolean) => void;
}

export default function AdoptInstanceDialog({
  customerId,
  customerName,
  environment,
  versionNumber,
  onClose,
  onAdopted,
}: Props) {
  const [preview, setPreview] = useState<AdoptionPreview | null>(null);
  const [loadError, setLoadError] = useState<HumanError | null>(null);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);
  // ICCINT-153 — Director 25.09.2026: „už niekoľko minút vidím tú istú obrazovku bez zmeny, bez
  // informácie, že niečo sa deje… neviem či skutočne niečo sa robí, alebo zamrzol systém."
  // Prenáša sa zdrojový kód, stavajú sa obrazy, reštartujú kontajnery — a na obrazovke jedno slovo.
  const [priebeh, setPriebeh] = useState<DeployProgress | null>(null);

  // Kým beží, pýtame sa, v ktorom kroku to je. Nie častejšie než raz za dve sekundy: je to údaj pre
  // oko, nie meranie — a pýtať sa v slučke by zaťažilo kokpit počas jeho najdrahšej práce.
  useEffect(() => {
    if (!busy) return;
    let zruene = false;
    const tik = () => {
      getDeployProgress(customerId, environment)
        .then((p) => { if (!zruene) setPriebeh(p); })
        .catch(() => { /* priebeh je doplnková informácia — jeho výpadok nesmie nič zhodiť */ });
    };
    tik();
    const id = window.setInterval(tik, 2000);
    return () => { zruene = true; window.clearInterval(id); };
  }, [busy, customerId, environment]);

  useEffect(() => {
    let cancelled = false;
    getAdoptionPreview(customerId, environment)
      .then((p) => { if (!cancelled) setPreview(p); })
      .catch((err: unknown) => {
        if (!cancelled) setLoadError(humanizeApiError(err, "Náhľad prevzatia sa nepodarilo načítať"));
      });
    return () => { cancelled = true; };
  }, [customerId, environment]);

  const potvrdene = preview !== null && typed.trim() === preview.confirmation_phrase;

  async function adopt() {
    if (!preview || !potvrdene) return;
    setBusy(true);
    setError(null);
    try {
      const result = await adoptInstance(customerId, {
        version_number: versionNumber,
        environment,
        confirm: typed.trim(),
      });
      onAdopted(
        result.ok
          ? `Inštalácia prevzatá a verzia ${versionNumber} nasadená.`
          : `Prevzatie prebehlo, ale nasadenie zlyhalo${result.event.detail ? ` — ${result.event.detail}` : ""}.`,
        result.ok,
      );
      onClose();
    } catch (err) {
      setError(humanizeApiError(err, "Prevzatie zlyhalo"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex overflow-y-auto bg-black/50 p-4" role="dialog" aria-modal="true" aria-labelledby="adopt-instance-title">
      <div className="m-auto w-full max-w-2xl rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-5 shadow-xl">
        <h2 id="adopt-instance-title" className="text-sm font-semibold text-[var(--color-text-primary)]">
          Prevziať inštaláciu — <span className="text-[var(--color-role-name,currentColor)]">{customerName}</span>
        </h2>

        {loadError && <ErrorNote error={loadError} className="mt-4" />}

        {!preview && !loadError && (
          <p className="mt-4 flex items-center gap-2 text-xs text-[var(--color-text-muted)]">
            <Loader2 className="w-3.5 h-3.5 animate-spin" /> Zisťujem, čo je v tom priečinku…
          </p>
        )}

        {preview && !preview.exists && (
          <p className="mt-4 text-sm text-[var(--color-text-secondary)]">
            Priečinok <span className="font-mono text-[var(--color-role-code,currentColor)]">{preview.instance_dir}</span> neexistuje — preberať
            niet čo. Použi bežné <b>Nasadiť</b>; vytvorí sa sám.
          </p>
        )}

        {preview && preview.exists && preview.already_ours && (
          <p className="mt-4 text-sm text-[var(--color-text-secondary)]">
            Priečinok <span className="font-mono text-[var(--color-role-code,currentColor)]">{preview.instance_dir}</span> už NEX Studio Visual spravuje —
            preberať niet čo. Použi bežné <b>Nasadiť</b>.
          </p>
        )}

        {preview && preview.exists && !preview.already_ours && (
          <>
            <div className="mt-4 rounded-lg border border-[var(--color-status-warning)]/50 bg-[var(--color-status-warning)]/10 p-3">
              <div className="flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 text-[var(--color-status-warning)] mt-0.5 shrink-0" />
                <div className="text-xs text-[var(--color-text-secondary)] space-y-1">
                  <p>
                    V priečinku <span className="font-mono text-[var(--color-role-code,currentColor)]">{preview.instance_dir}</span> je nasadenie,
                    ktoré NEX Studio Visual nevytvorilo — je písané ručne.
                  </p>
                  {preview.running_containers.length > 0 && (
                    <p>
                      <b>Práve z neho beží:</b>{" "}
                      <span className="font-mono text-[var(--color-role-code,currentColor)]">{preview.running_containers.join(", ")}</span>. Nasadenie
                      ich nahradí verziou <span className="text-[var(--color-role-version,currentColor)]">{versionNumber}</span>.
                    </p>
                  )}
                </div>
              </div>
            </div>

            {preview.blocking.length > 0 && (
              /* ICCINT-130 — keď by prevzatie niečo zmazalo, povie sa to PRED potvrdením a tlačidlo
                 sa neponúkne. Dovtedy náhľad hovoril len to, ktoré SÚBORY sa presunú — a to nie je
                 údaj, na základe ktorého sa dá rozhodnúť. */
              <div className="mt-4 rounded-lg border border-[var(--color-state-error-border)] bg-[var(--color-state-error-bg)] p-3">
                <p className="text-xs font-semibold text-[var(--color-state-error-fg)]">
                  Prevzatie by z tejto inštalácie niečo zmazalo — preto sa neponúka
                </p>
                <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-[var(--color-state-error-fg)]">
                  {preview.blocking.map((v) => (
                    <li key={v}>{v}</li>
                  ))}
                </ul>
                <p className="mt-1.5 text-[11px] text-[var(--color-text-muted)]">
                  Nič sa nezmenilo. Tieto vlastnosti treba najprv doplniť do generátora.
                </p>
              </div>
            )}

            <dl className="mt-4 space-y-2 text-xs">
              {preview.carried_over.length > 0 && (
                <div>
                  <dt className="font-medium text-[var(--color-text-secondary)]">
                    Prenesie sa (vie to len táto inštalácia):
                  </dt>
                  <dd className="mt-0.5 text-[var(--color-text-muted)]">
                    <ul className="list-disc space-y-0.5 pl-4">
                      {preview.carried_over.map((v) => (
                        <li key={v}>{v}</li>
                      ))}
                    </ul>
                  </dd>
                </div>
              )}
              <div>
                <dt className="font-medium text-[var(--color-text-secondary)]">Odloží sa bokom (nezmaže):</dt>
                <dd className="mt-0.5 font-mono text-[var(--color-text-muted)]">
                  {preview.set_aside.length === 0
                    ? "nič"
                    : preview.set_aside.map(([z, na]) => `${z} → ${na}`).join(", ")}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[var(--color-text-secondary)]">Nedotkne sa:</dt>
                <dd className="mt-0.5 font-mono text-[var(--color-text-muted)]">
                  {preview.untouched.length === 0 ? "nič iné tam nie je" : preview.untouched.join(", ")}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[var(--color-text-secondary)]">Prihlasovacie údaje a dáta:</dt>
                <dd className="mt-0.5 text-[var(--color-text-muted)]">
                  zachovajú sa — databáza v tom priečinku beží so svojím heslom
                </dd>
              </div>
            </dl>

            <label className="mt-4 block text-xs font-medium text-[var(--color-text-secondary)]" htmlFor="adopt-confirm">
              Na potvrdenie odpíš <span className="font-mono text-[var(--color-role-code,currentColor)]">{preview.confirmation_phrase}</span>
            </label>
            <input
              id="adopt-confirm"
              spellCheck={false}
              autoComplete="off"
              className="mt-1 w-full rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)] px-3 py-2 font-mono text-sm text-[var(--color-text-primary)] focus:border-primary-500 focus:outline-none"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
            />
            <p className="mt-1 text-[11px] text-[var(--color-text-muted)]">
              Odpísanie je poistka proti prevzatiu nesprávnej inštalácie — priečinok sa u troch zákazníkov
              volá rovnako. Po prevzatí sa tento priečinok stane spravovaným a ďalšie nasadenia doň pôjdu
              jedným kliknutím.
            </p>

            <ErrorNote error={error} className="mt-3" />
            {/* DEV-644 — the adoption is a deploy with one step more: the same bar and steps as the deploy pages. */}
            {busy && priebeh?.bezi && <DeployProgressPanel progress={priebeh} />}
          </>
        )}

        <div className="mt-5 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="rounded-lg border border-[var(--color-border-default)] px-3 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50 transition-colors"
          >
            Zrušiť
          </button>
          {preview && preview.exists && !preview.already_ours && (
            <button
              type="button"
              onClick={adopt}
              disabled={busy || !potvrdene || !preview.can_adopt}
              title={
                !preview.can_adopt
                  ? "Prevzatie by z tejto inštalácie niečo zmazalo — dôvod je vyššie."
                  : potvrdene
                    ? undefined
                    : `Najprv odpíš „${preview.confirmation_phrase}“.`
              }
              className="rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
            >
              {busy ? progressDescription(priebeh) : `Prevziať a nasadiť ${versionNumber}`}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
