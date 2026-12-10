/**
 * DEV-673 — values of the customer's settings Dedo proposes, taken with one click or turned down.
 *
 * 08.12.2026 Dedo handed twelve addresses of the NEX Genesis servers as a table and the Manažér copied them one by one
 * into Zákazníci → Upraviť zákazníka. Director: „Navrhni niečo aby som to nemusel takto po jednom copy-paste
 * prenášať.“ — „Súhlasím, implementuj DEV-672 a DEV-673.“
 *
 * The bar says who proposes (Dedo, not the Manažér), shows each setting by its name with today's value and the proposed
 * one, and offers „Použiť“ (the values join the customer's settings under the Manažér's account) and „Zamietnuť“.
 * Both carry the proposal on the screen: a newer one Dedo wrote meanwhile is refused by the server, and the bar then
 * reads the newer one and says why. A secret never comes this way.
 */

import { useCallback, useEffect, useState } from "react";
import { Check, Lightbulb, X } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import { ApiError } from "@/services/api";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import {
  applyDedoSettingsProposal,
  getDedoSettingsProposal,
  rejectDedoSettingsProposal,
  type DedoSettingsProposal,
} from "@/services/api/customers";
import type { CustomerRead } from "@/types/customer";
import { countWords } from "@/lib/slovakCount";

interface Props {
  customerId: string;
  /** The values were taken — the customer as the server has it now. */
  onApplied: (customer: CustomerRead) => void | Promise<void>;
}

export default function DedoSettingsProposalBar({ customerId, onApplied }: Props) {
  const [proposal, setProposal] = useState<DedoSettingsProposal | null>(null);
  const [busy, setBusy] = useState<"apply" | "reject" | null>(null);
  const [error, setError] = useState<HumanError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setProposal(await getDedoSettingsProposal(customerId));
    } catch {
      // Reading the proposal is a courtesy: without it the form works as before.
      setProposal(null);
    }
  }, [customerId]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!proposal) return notice ? <p className="text-xs text-[var(--color-text-secondary)]">{notice}</p> : null;

  async function decide(verb: "apply" | "reject") {
    if (!proposal || busy) return;
    setBusy(verb);
    setError(null);
    setNotice(null);
    try {
      if (verb === "apply") {
        const customer = await applyDedoSettingsProposal(customerId, proposal.id);
        setProposal(null);
        setNotice(`Použité: ${proposal.items.length} nastavení od Deda je uložených pri zákazníkovi.`);
        await onApplied(customer);
      } else {
        await rejectDedoSettingsProposal(customerId, proposal.id);
        setProposal(null);
        setNotice("Návrh od Deda je zamietnutý — nastavenia zákazníka sa nezmenili.");
      }
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 409) {
        setNotice(err.message || "Návrh sa medzitým zmenil.");
        await load();
      } else {
        setError(humanizeApiError(err, verb === "apply" ? "Použitie návrhu zlyhalo" : "Zamietnutie návrhu zlyhalo"));
      }
    } finally {
      setBusy(null);
    }
  }

  const n = proposal.items.length;
  return (
    <section
      aria-label="Návrh nastavení od Deda"
      className="overflow-hidden rounded-lg border border-[var(--color-state-info-fg)] bg-[var(--color-state-info-bg)]"
    >
      <header className="flex items-center gap-2 px-3 py-2 text-xs font-semibold text-[var(--color-state-info-fg)]">
        <Lightbulb className="h-4 w-4" aria-hidden="true" />
        {`Dedo (náš technický tím) navrhuje ${countWords(n, "nastavenie", "nastavenia", "nastavení")}`}
      </header>
      {notice && <p className="px-3 pb-1 text-xs text-[var(--color-text-secondary)]">{notice}</p>}
      <table className="w-full border-t border-[var(--color-border-default)] bg-[var(--color-surface)] text-xs">
        <thead>
          <tr className="text-left text-[11px] text-[var(--color-text-muted)]">
            <th className="px-3 py-1 font-medium">Nastavenie</th>
            <th className="px-3 py-1 font-medium">Dnes</th>
            <th className="px-3 py-1 font-medium">Navrhované</th>
          </tr>
        </thead>
        <tbody>
          {proposal.items.map((item) => (
            <tr key={item.key} className="border-t border-[var(--color-border-default)]">
              <td className="px-3 py-1">
                <span className="block text-[var(--color-text-primary)]">{item.label}</span>
                {item.label !== item.key && (
                  <span className="block font-mono text-[10px] text-[var(--color-role-code,var(--color-text-muted))]">
                    {item.key}
                  </span>
                )}
              </td>
              <td className="px-3 py-1 font-mono text-[var(--color-text-muted)]">{item.current || "—"}</td>
              <td className="px-3 py-1 font-mono font-medium text-[var(--color-state-success-fg)]">{item.proposed}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="flex items-center justify-end gap-2 border-t border-[var(--color-border-default)] px-3 py-2">
        <ErrorNote error={error} className="mr-auto" />
        <button
          type="button"
          onClick={() => void decide("reject")}
          disabled={busy !== null}
          className="inline-flex items-center gap-1 rounded border border-[var(--color-border-default)] px-3 py-1 text-xs text-[var(--color-text-secondary)] disabled:opacity-50"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
          Zamietnuť
        </button>
        <button
          type="button"
          onClick={() => void decide("apply")}
          disabled={busy !== null}
          className="inline-flex items-center gap-1 rounded bg-[var(--color-accent-primary)] px-3 py-1 text-xs font-medium text-white disabled:opacity-50"
        >
          <Check className="h-3.5 w-3.5" aria-hidden="true" />
          Použiť
        </button>
      </div>
    </section>
  );
}
