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
 *
 * DEV-672 — read by names in groups, the state in colour. 08.12.2026 the twelve addresses of the NEX Genesis servers for
 * NEX DualBook stood as one grey list of variables, each named twice. Director: „Je to neprehladné monotónne, prosím
 * spraviť živšie s fabami.“ A group is the app's `# @group`; an app that names none is grouped by the first word of its
 * variables and says so. Each field: its name, its sentence (`# @hint`), its state — missing (required, empty), filled,
 * stored (a secret), optional — and the variable once, small.
 *
 * DEV-873 — a setting may have its own value for PROD. NEX DualBook for MÁGERSTAV has twelve addresses of NEX Genesis
 * servers that exist only next to UAT. Each field says where its value holds; „Iná hodnota pre PROD“ opens a PROD field
 * under it, whose empty value switches the setting off in PROD, and „Rovnaká ako v UAT“ takes it away again. A secret
 * PROD value is write-only like any other secret. Without `prod` (the row on UAT / PROD) the fields write the base value.
 *
 * DEV-929 — `uatOnly`: a UAT tester changes the values for UAT alone (PROD keeps its own, the server sees to it); the
 * heading says so and a secret is named with its state, never asked for — keys are entered by the Manažér.
 */

import { CircleAlert, CircleCheck, Circle, Lock } from "lucide-react";

import SecretInput from "@/components/customers/SecretInput";
import { customerSettings, type ProdForm } from "@/lib/customerSettings";
import type { CustomerSetting, CustomerSettingsContract } from "@/types/customer";

const INPUT =
  "mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-sm text-[var(--color-text-primary)]";

/** DEV-873 — the customer's own PROD values as the form holds them, and how it changes them. */
interface ProdValues extends ProdForm {
  onOpen: (key: string, open: boolean) => void;
  onValue: (key: string, value: string) => void;
  onSecret: (key: string, value: string) => void;
}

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
  /** DEV-873 — the PROD values of their own; absent = the fields write one value for UAT and PROD. */
  prod?: ProdValues;
  /** DEV-929 — the values hold for UAT alone and the secrets are read only (a UAT tester's window). */
  uatOnly?: boolean;
}

/** DEV-929 — what a UAT tester reads in place of a secret field. @internal — exported for its test. */
export const SECRET_BY_MANAZER = "Tajné kódy zadáva Manažér.";
/** DEV-1073 — a bank setting the cockpit points in UAT at its test bank (`# @uat-bank`): the customer's value is PROD's. */
const UAT_BANK_WRITTEN = "V UAT sem NEX Studio Visual zapisuje skúšobnú banku UAT — hodnota zákazníka platí len v PROD.";

/** DEV-672 — the four states of a field, each with its colour and its word. */
type FieldState = "missing" | "filled" | "stored" | "optional";

const STATE: Record<FieldState, { word: string; tone: string; edge: string }> = {
  missing: {
    word: "chýba",
    tone: "bg-[var(--color-state-error-bg)] text-[var(--color-state-error-fg)]",
    edge: "border-l-[var(--color-state-error-fg)]",
  },
  filled: {
    word: "vyplnené",
    tone: "bg-[var(--color-state-success-bg)] text-[var(--color-state-success-fg)]",
    edge: "border-l-[var(--color-state-success-fg)]",
  },
  stored: {
    word: "uložené",
    tone: "bg-[var(--color-state-info-bg)] text-[var(--color-state-info-fg)]",
    edge: "border-l-[var(--color-state-info-fg)]",
  },
  optional: {
    word: "nepovinné",
    tone: "bg-[var(--color-state-muted-bg,var(--color-surface))] text-[var(--color-text-muted)]",
    edge: "border-l-[var(--color-border-default)]",
  },
};

/** DEV-873 — a PROD value of its own: entered, stored (a secret), or empty = the setting switched off in PROD. */
const PROD_OFF = {
  word: "v PROD vypnuté",
  tone: "bg-[var(--color-state-muted-bg,var(--color-surface))] text-[var(--color-text-muted)]",
};

const LINK = "text-[11px] font-medium text-[var(--color-text-link)] underline hover:text-[var(--color-accent-primary-hover)]";

function StateIcon({ state }: { state: FieldState }) {
  const cls = "h-3 w-3";
  if (state === "missing") return <CircleAlert className={cls} aria-hidden="true" />;
  if (state === "filled") return <CircleCheck className={cls} aria-hidden="true" />;
  if (state === "stored") return <Lock className={cls} aria-hidden="true" />;
  return <Circle className={cls} aria-hidden="true" />;
}

interface Group {
  title: string;
  /** The app named it (`# @group`) — otherwise the family of variables it was gathered by. */
  named: boolean;
  fields: CustomerSetting[];
}

/** DEV-672 — the app's groups in file order; settings without one are gathered by the first word of their variable. */
function groupsOf(fields: CustomerSetting[]): Group[] {
  const groups: Group[] = [];
  const at = new Map<string, Group>();
  for (const s of fields) {
    const named = !!s.group;
    const id = named ? `g:${s.group}` : `v:${s.key.split("_")[0]}`;
    let group = at.get(id);
    if (!group) {
      group = { title: named ? (s.group as string) : `${s.key.split("_")[0]}_…`, named, fields: [] };
      at.set(id, group);
      groups.push(group);
    }
    group.fields.push(s);
  }
  return groups;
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
  prod,
  uatOnly = false,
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

  const stateOf = (s: CustomerSetting): FieldState => {
    if (s.kind === "customer_secret") {
      if ((secrets[s.key] ?? "").trim()) return "filled";
      if (storedSecrets.includes(s.key)) return "stored";
    } else if ((values[s.key] ?? "").trim()) {
      return "filled";
    }
    return s.required ? "missing" : "optional";
  };
  const groups = groupsOf(fields);
  const missing = fields.filter((s) => stateOf(s) === "missing");
  const unnamedGroups = groups.some((g) => !g.named);
  const anyProd = !!prod && fields.some((s) => prod.open.includes(s.key));

  /** DEV-873 — where the field's value holds and, opened, its PROD value with what an empty one means. */
  const prodPart = (s: CustomerSetting) => {
    if (!prod) return null;
    const secret = s.kind === "customer_secret";
    if (!prod.open.includes(s.key))
      return (
        <span className="mt-1 flex flex-wrap items-center gap-x-2 text-[11px] text-[var(--color-text-muted)]">
          Platí v UAT aj PROD.
          <button type="button" onClick={() => prod.onOpen(s.key, true)} className={LINK}>
            Iná hodnota pre PROD
          </button>
        </span>
      );
    const typed = ((secret ? prod.secrets : prod.values)[s.key] ?? "").trim();
    const stored = secret && prod.storedSecrets.includes(s.key);
    const state = typed ? STATE.filled : stored ? STATE.stored : s.required ? STATE.missing : PROD_OFF;
    const word = typed ? STATE.filled.word : stored ? STATE.stored.word : PROD_OFF.word;
    const label = `${s.label} — hodnota pre PROD`;
    return (
      <div data-testid={`prod-${s.key}`} className="mt-2 rounded border border-dashed border-[var(--color-border-default)] p-2 text-xs">
        <span className="flex items-center justify-between gap-2">
          <span className="text-[11px] text-[var(--color-text-secondary)]">
            Hodnota vyššie platí v UAT. <span className="font-medium text-[var(--color-text-primary)]">Hodnota pre PROD:</span>
          </span>
          <span className={`flex shrink-0 items-center gap-1 rounded-full px-1.5 py-0.5 text-[10px] font-medium ${state.tone}`}>
            {word}
          </span>
        </span>
        {secret ? (
          <SecretInput
            value={prod.secrets[s.key] ?? ""}
            onChange={(value) => prod.onSecret(s.key, value)}
            stored={stored}
            newPlaceholder="prázdne = v PROD vypnuté"
            label={label}
            className={INPUT}
          />
        ) : (
          <input
            aria-label={label}
            spellCheck={false}
            type="text"
            autoComplete="off"
            value={prod.values[s.key] ?? ""}
            onChange={(e) => prod.onValue(s.key, e.target.value)}
            placeholder="prázdne = v PROD vypnuté"
            className={INPUT}
          />
        )}
        <span className="mt-1 flex flex-wrap items-center gap-x-2 text-[11px] text-[var(--color-text-muted)]">
          {stored && !typed
            ? "V PROD platí vlastná uložená hodnota — prázdne pole ju nemení."
            : "Prázdne pole = v PROD vypnuté: aplikácia toto nastavenie v PROD nedostane."}
          {s.required && !typed && !stored && (
            <span className="text-[var(--color-state-error-fg)]">Povinné — PROD sa bez neho nenasadí.</span>
          )}
          <button type="button" onClick={() => prod.onOpen(s.key, false)} className={LINK}>
            Rovnaká ako v UAT
          </button>
        </span>
      </div>
    );
  };

  return (
    <fieldset className="space-y-3 rounded-lg border border-[var(--color-border-default)] p-3">
      <legend className="px-1 text-xs font-semibold text-[var(--color-text-secondary)]">
        {`Nastavenia aplikácie ${app} pre ${customer.trim() ? `zákazníka ${customer.trim()}` : "tohto zákazníka"} — ${
          uatOnly
            ? "zmena platí len pre UAT, PROD si ponechá doterajšie hodnoty"
            : `platia v UAT aj PROD${anyProd ? ", okrem tých s vlastnou hodnotou pre PROD" : ""}`
        }`}
      </legend>
      {problems.length > 0 && (
        <p role="alert" className="text-[11px] text-[var(--color-state-error-fg)]">
          Aplikácia má v nastaveniach chybu, nasadenie sa nespustí, kým ju neopraví: {problems.join("; ")}.
        </p>
      )}
      {fields.length > 0 && (
        <p
          data-testid="settings-summary"
          className={`flex items-center gap-1.5 rounded px-2 py-1 text-xs font-medium ${
            missing.length > 0 ? STATE.missing.tone : STATE.filled.tone
          }`}
        >
          <StateIcon state={missing.length > 0 ? "missing" : "filled"} />
          {missing.length > 0
            ? `Chýba ${missing.length} z ${fields.filter((s) => s.required).length} povinných nastavení — bez nich sa nasadenie nespustí.`
            : "Všetky povinné nastavenia sú vyplnené."}
        </p>
      )}
      {groups.map((group) => {
        const done = group.fields.filter((s) => ["filled", "stored"].includes(stateOf(s))).length;
        const lacking = group.fields.some((s) => stateOf(s) === "missing");
        const tone = lacking ? STATE.missing : done === group.fields.length ? STATE.filled : STATE.optional;
        return (
          <section
            key={group.title}
            aria-label={`Skupina ${group.title}`}
            className="overflow-hidden rounded-md border border-[var(--color-border-default)]"
          >
            <header className={`flex items-center justify-between gap-2 px-3 py-1.5 ${tone.tone}`}>
              <span className={`text-xs font-semibold ${group.named ? "" : "font-mono"}`}>{group.title}</span>
              <span data-testid="group-count" className="flex items-center gap-1 text-[11px] font-medium">
                <StateIcon state={lacking ? "missing" : done === group.fields.length ? "filled" : "optional"} />
                {`vyplnené ${done} / ${group.fields.length}`}
              </span>
            </header>
            <div className="grid grid-cols-1 gap-3 p-3 sm:grid-cols-2">
              {group.fields.map((s) => {
                const secret = s.kind === "customer_secret";
                const state = stateOf(s);
                return (
                  <div key={s.key}>
                    <label data-state={state} className={`block border-l-2 pl-2 text-xs ${STATE[state].edge}`}>
                      <span className="flex items-center justify-between gap-2">
                        <span className="font-medium text-[var(--color-text-primary)]">
                          {s.label}
                          {s.required && (
                            <span className="text-[var(--color-state-error-fg)]" title="Povinné — bez neho sa nasadenie nespustí">
                              {" "}
                              *
                            </span>
                          )}
                        </span>
                        <span
                          className={`flex shrink-0 items-center gap-1 rounded-full px-1.5 py-0.5 text-[10px] font-medium ${STATE[state].tone}`}
                        >
                          <StateIcon state={state} />
                          {STATE[state].word}
                        </span>
                      </span>
                      {s.hint && <span className="mt-0.5 block text-[11px] text-[var(--color-text-secondary)]">{s.hint}</span>}
                      {s.uat_bank && (
                        <span data-testid={`uat-bank-${s.key}`} className="mt-0.5 block text-[11px] text-[var(--color-text-secondary)]">
                          {UAT_BANK_WRITTEN}
                        </span>
                      )}
                      {secret && uatOnly ? (
                        <span data-testid={`secret-${s.key}`} className="mt-1 block text-[11px] text-[var(--color-text-secondary)]">
                          {SECRET_BY_MANAZER}
                        </span>
                      ) : secret ? (
                        <SecretInput
                          value={secrets[s.key] ?? ""}
                          onChange={(value) => onSecret(s.key, value)}
                          stored={storedSecrets.includes(s.key)}
                          newPlaceholder="uloží sa bezpečne"
                          reveal={onReveal ? () => onReveal(s.key) : undefined}
                          label={s.label}
                          className={INPUT}
                        />
                      ) : (
                        <input
                          aria-label={s.label}
                          spellCheck={false}
                          type="text"
                          autoComplete="off"
                          value={values[s.key] ?? ""}
                          onChange={(e) => onValue(s.key, e.target.value)}
                          className={INPUT}
                        />
                      )}
                      {s.labelled !== false && (
                        <span className="mt-1 block font-mono text-[10px] text-[var(--color-role-code,var(--color-text-muted))]">
                          {s.key}
                        </span>
                      )}
                    </label>
                    {prodPart(s)}
                  </div>
                );
              })}
            </div>
          </section>
        );
      })}
      {unnamedGroups && (
        <p className="text-[11px] text-[var(--color-text-muted)]">
          Skupiny označené menom premenných aplikácia ešte nepomenovala — slovenské názvy a skupiny doplní jej najbližšia
          verzia.
        </p>
      )}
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
