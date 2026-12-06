// DEV-540 — at each account the admin switches the agreement of the Staviteľ and Poradca.
//
// Director 21.11.2026 for the fast path it replaces (DEV-483): „Chcem aby táto možnosť bola nastaviteľná pre každého
// používateľa osobitne. Dôvodom je že pre Tibora a Nazara chcem zatiaľ ponechať terajší spôsob, aby jednotlivé otázky
// riešili po jednom.“ Off by default; on, the Staviteľ's questions, the Špecifikácia and the plan of that account's
// projects are settled by the Staviteľ and Poradca in rounds, the account decides only what is his and their disagreement.

import { useCallback, useEffect, useState } from "react";

import {
  listAgreementAccountsApi,
  setAgreementApi,
  type AgreementAccount,
} from "@/services/api/agreement";
import { humanizeApiError } from "@/services/apiError";

export default function AgreementPanel() {
  const [accounts, setAccounts] = useState<AgreementAccount[]>([]);
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setAccounts(await listAgreementAccountsApi());
      setError(null);
    } catch (e: unknown) {
      setError(
        humanizeApiError(
          e,
          "Nastavenie dohody Staviteľa a Poradcu sa nepodarilo načítať",
        ).message,
      );
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function toggle(account: AgreementAccount) {
    setSaving(account.id);
    setError(null);
    try {
      const saved = await setAgreementApi(account.id, !account.on);
      setAccounts((rows) =>
        rows.map((row) => (row.id === saved.id ? saved : row)),
      );
    } catch (e: unknown) {
      setError(humanizeApiError(e, "Nastavenie sa nepodarilo uložiť").message);
    } finally {
      setSaving(null);
    }
  }

  return (
    <section className="mt-6 space-y-2" aria-labelledby="agreement-title">
      <h3
        id="agreement-title"
        className="text-sm font-semibold text-[var(--color-text-primary)]"
      >
        Dohoda Staviteľa a Poradcu
      </h3>
      <p className="text-xs text-[var(--color-text-muted)]">
        Zapnuté: v projektoch konta odpovedá na otázky Staviteľa a posudzuje
        Špecifikáciu aj plán Poradca — Staviteľ jeho odpovede vyhodnotí a
        nesúhlas mu vráti s dôvodom. Ty rozhoduješ len to, čo smie rozhodnúť iba
        Manažér, a to, na čom sa nedohodnú ani po počte kôl z nastavení systému;
        ich rozhovor vidíš v Riadiacom centre. Vypnuté: otázky a schválenia po
        jednej ako doteraz.
      </p>
      {error && (
        <p role="alert" className="text-xs text-[var(--color-state-error-fg)]">
          {error}
        </p>
      )}
      {accounts.length > 0 && (
        <ul className="divide-y divide-[var(--color-border-default)] text-xs">
          {accounts.map((account) => (
            <li key={account.id} className="flex items-center gap-4 py-1.5">
              <span className="min-w-0 sm:w-72 sm:shrink-0 text-[var(--color-text-primary)]">
                <span className="text-[var(--color-role-name,currentColor)]">{account.username}</span>
                {account.name && (
                  <span className="text-[var(--color-text-muted)]">
                    {" "}
                    · {account.name}
                  </span>
                )}
              </span>
              <label className="flex shrink-0 items-center gap-2 text-[var(--color-text-secondary)]">
                <input
                  type="checkbox"
                  checked={account.on}
                  disabled={saving !== null}
                  onChange={() => void toggle(account)}
                  aria-label={`Dohoda Staviteľa a Poradcu pre konto ${account.username}`}
                />
                {account.on ? "zapnuté" : "vypnuté"}
              </label>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
