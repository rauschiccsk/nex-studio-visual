// DEV-769 — at each account the admin switches whether it is a „UAT tester“.
//
// Director 16.12.2026: „Chcel by som však aby sme opravili kokpit tak, aby si mohol plnohodnotne otestovať celý UAT.
// Chcel by som aj do budúcna aby UAT bol testovaný úplne automatizovane s agentom.“ — „Súhlasím, založ tikety a začni
// rolou UAT tester.“ A tester sees the projects running in UAT, opens the app, records what works and what does not and
// files „Nefunguje v UAT“; it does not build, deploy, postpone or accept. The admin account, his own and an account that
// owns projects cannot be one — the backend says why, and the panel shows it at the account.

import { useCallback, useEffect, useState } from "react";

import { listUatTestersApi, setUatTesterApi, type UatTesterAccount } from "@/services/api/users";
import { humanizeApiError } from "@/services/apiError";

export default function UatTesterPanel() {
  const [accounts, setAccounts] = useState<UatTesterAccount[]>([]);
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setAccounts(await listUatTestersApi());
      setError(null);
    } catch (e: unknown) {
      setError(humanizeApiError(e, "Kontá s prístupom len do UAT sa nepodarilo načítať").message);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function toggle(account: UatTesterAccount) {
    setSaving(account.id);
    setError(null);
    try {
      const saved = await setUatTesterApi(account.id, !account.on);
      setAccounts((rows) => rows.map((row) => (row.id === saved.id ? saved : row)));
    } catch (e: unknown) {
      setError(humanizeApiError(e, "Nastavenie sa nepodarilo uložiť").message);
    } finally {
      setSaving(null);
    }
  }

  return (
    <section className="mt-6 space-y-2" aria-labelledby="uat-tester-title">
      <h3 id="uat-tester-title" className="text-sm font-semibold text-[var(--color-text-primary)]">
        Prístup len do UAT
      </h3>
      <p className="text-xs text-[var(--color-text-muted)]">
        Zapnuté: konto vidí len projekty, ktoré bežia v UAT — otvorí aplikáciu, prejde skúšky, pri každej zapíše, či
        funguje, a k tomu, čo nefunguje, založí tiket „Nefunguje v UAT“. Nestavia, nenasadzuje, neodkladá skúšky ani
        neprijíma verziu — to ostáva Manažérovi. Vypnuté: bežné konto.
      </p>
      {error && (
        <p role="alert" className="text-xs text-[var(--color-state-error-fg)]">
          {error}
        </p>
      )}
      {accounts.length > 0 && (
        <ul className="divide-y divide-[var(--color-border-default)] text-xs">
          {accounts.map((account) => (
            <li key={account.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-1.5">
              <span className="min-w-0 text-[var(--color-text-primary)] sm:w-72 sm:shrink-0">
                <span className="text-[var(--color-role-name,currentColor)]">{account.username}</span>
                {account.name && <span className="text-[var(--color-text-muted)]"> · {account.name}</span>}
              </span>
              <label className="flex shrink-0 items-center gap-2 text-[var(--color-text-secondary)]">
                <input
                  type="checkbox"
                  checked={account.on}
                  // Turning it off is always possible; on — only where the backend said the account can be one.
                  disabled={saving !== null || (!account.on && account.why_not !== null)}
                  onChange={() => void toggle(account)}
                  aria-label={`Prístup len do UAT — konto ${account.username}`}
                />
                {account.on ? "zapnuté" : "vypnuté"}
              </label>
              {!account.on && account.why_not && (
                <span className="text-[var(--color-text-muted)]">{account.why_not}</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
