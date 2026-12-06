/**
 * DEV-72 — the settings the app asks of each customer, in the customer form.
 *
 * The app marks them in its `.env.example` (`@customer`, `@customer-secret`, `required`, `@public-url`); the cockpit
 * reads that and shows one field per setting with the app's own words. A stored secret reads as asterisks; only the
 * Administrator may show it with the eye (DEV-437) — an empty field keeps it. The public address is filled in by the
 * cockpit at deploy, so it is named, not asked for.
 *
 * DEV-590 — the heading names the app and the customer and says the settings hold in UAT and PROD alike: a company is a
 * customer of each app apart (MÁGERSTAV of four). Director 01.12.2026: „…nie je mi jasné pre ktorú aplikáciu treba
 * vytvoriť Claude token“.
 */

import SecretInput from "@/components/customers/SecretInput";
import { customerSettings } from "@/lib/customerSettings";
import type { CustomerSettingsContract } from "@/types/customer";

const INPUT =
  "mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-sm text-[var(--color-text-primary)]";

interface Props {
  /** DEV-590 — the app the settings are for (the project's name). */
  app: string;
  /** DEV-590 — the customer's name; empty while a new customer has none yet. */
  customer: string;
  contract: CustomerSettingsContract | null;
  values: Record<string, string>;
  onValue: (key: string, value: string) => void;
  secrets: Record<string, string>;
  onSecret: (key: string, value: string) => void;
  /** Secrets that already have a stored value (editing an existing customer). */
  storedSecrets: string[];
  /** DEV-437 — for the Administrator only: fetches a stored secret for the eye. */
  onReveal?: (key: string) => Promise<string>;
}

export default function CustomerSettingsFields({
  app,
  customer,
  contract,
  values,
  onValue,
  secrets,
  onSecret,
  storedSecrets,
  onReveal,
}: Props) {
  const fields = customerSettings(contract);
  // DEV-164: a Web project's administration has an address of its own — the cockpit fills it in like the web's.
  const publicUrl = (contract?.settings ?? []).filter((s) => s.kind === "public_url" || s.kind === "public_url_admin");
  // DEV-409: the narrow public entry — the cockpit sets its tunnel up and writes its address; the label is the prefix.
  const ingress = (contract?.settings ?? []).filter((s) => s.kind === "public_ingress");
  // DEV-585: links to another app of the same customer — written by NEX Studio Visual from its installation there.
  const links = (contract?.settings ?? []).filter((s) => s.kind === "app_url" || s.kind === "app_secret");
  const problems = contract?.problems ?? [];
  if (fields.length === 0 && publicUrl.length === 0 && ingress.length === 0 && links.length === 0 && problems.length === 0)
    return null;

  return (
    <fieldset className="space-y-3 rounded-lg border border-[var(--color-border-default)] p-3">
      <legend className="px-1 text-xs font-semibold text-[var(--color-text-secondary)]">
        {`Nastavenia aplikácie ${app} pre ${customer.trim() ? `zákazníka ${customer.trim()}` : "tohto zákazníka"} — platia v UAT aj PROD`}
      </legend>
      {problems.length > 0 && (
        <p role="alert" className="text-[11px] text-[var(--color-state-error-fg)]">
          Aplikácia má v nastaveniach chybu, nasadenie sa nespustí, kým ju neopraví: {problems.join("; ")}.
        </p>
      )}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {fields.map((s) => {
          const secret = s.kind === "customer_secret";
          const stored = secret && storedSecrets.includes(s.key);
          return (
            <label key={s.key} className="block text-xs">
              <span className="text-[var(--color-text-secondary)]">
                {s.label}
                {s.required && (
                  <span className="text-[var(--color-state-error-fg)]" title="Povinné — bez neho sa nasadenie nespustí">
                    {" "}
                    *
                  </span>
                )}
              </span>
              {secret ? (
                <SecretInput
                  value={secrets[s.key] ?? ""}
                  onChange={(value) => onSecret(s.key, value)}
                  stored={stored}
                  newPlaceholder="uloží sa bezpečne"
                  reveal={onReveal ? () => onReveal(s.key) : undefined}
                  label={s.label}
                  className={INPUT}
                />
              ) : (
                <input
                  spellCheck={false}
                  type="text"
                  autoComplete="off"
                  value={values[s.key] ?? ""}
                  onChange={(e) => onValue(s.key, e.target.value)}
                  className={INPUT}
                />
              )}
              <span className="mt-1 block font-mono text-[10px] text-[var(--color-role-code,var(--color-text-muted))]">{s.key}</span>
            </label>
          );
        })}
      </div>
      {publicUrl.length > 0 && (
        <p className="text-[11px] text-[var(--color-text-muted)]">
          Adresu aplikácie ({publicUrl.map((s) => s.key).join(", ")}) dopĺňa NEX Studio Visual samo pri nasadení — presne tú, na
          ktorej inštalácia beží.
        </p>
      )}
      {ingress.map((s) => (
        <p key={s.key} className="text-[11px] text-[var(--color-text-muted)]">
          Úzky verejný vstup: z internetu pôjdu do aplikácie len cesty {s.label} — tunel Cloudflare zriadi NEX Studio Visual pri
          nasadení a adresu ({s.key}) zapíše sám.
        </p>
      ))}
      {links.map((s) => (
        <p key={s.key} className="text-[11px] text-[var(--color-text-muted)]">
          {s.kind === "app_url" ? "Adresu" : "Kľúč"} aplikácie {s.label.split(" ")[0]} ({s.key}) doplní NEX Studio Visual samo
          pri nasadení — z jej inštalácie u tohto zákazníka v tom istom prostredí (UAT z UAT, PROD z PROD).
          {s.required ? " Bez nej sa táto aplikácia nenasadí." : ""}
        </p>
      ))}
      {fields.some((s) => s.required) && (
        <p className="text-[11px] text-[var(--color-text-muted)]">* povinné — bez nich sa nasadenie nespustí.</p>
      )}
    </fieldset>
  );
}
