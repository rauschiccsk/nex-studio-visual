// DEV-584 — what a customer lacks before a deploy, asked for right in the customer's row on UAT and PROD: the settings
// the app requires (the same fields as in Zákazníci, secrets hidden) and „Uložiť a nasadiť“. DEV-585 — an app of NEX
// Studio Visual the deployed one needs at the same customer: named, with the way to its own row.
//
// Director 01.12.2026, on NEX Finance in Sprievodca's step UAT: „Ak nejaké nastavenia chýbajú Sprievodca musí ich
// vypítať, aby nebolo potrebné opustiť Sprievodcu“ — on the proposal: „Súhlasím“.
//
// DEV-873 — a required setting the customer has switched off in PROD (an empty PROD value) is missing on PROD only;
// what the row takes for it becomes the customer's PROD value, UAT keeps its own. Every other one is the base value.

import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Loader2, Save } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import CustomerSettingsFields from "@/components/customers/CustomerSettingsFields";
import DedoSettingsProposalBar from "@/components/customers/DedoSettingsProposalBar";
import SecretInput from "@/components/customers/SecretInput";
import { listCustomers, updateCustomer } from "@/services/api/customers";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { useActiveContextStore } from "@/store/activeContextStore";
import { ADMIN_PASSWORD_LABEL, type CustomerSettingsContract } from "@/types/customer";
import type { DeployMissing } from "@/types/deploy";

const INPUT =
  "mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-sm text-[var(--color-text-primary)]";

export default function DeployMissingPanel({
  projectSlug,
  appName,
  customerId,
  customerName,
  environment,
  missing,
  onSaved,
  onProposalApplied,
}: {
  projectSlug: string;
  /** DEV-590 — the app and the customer the settings are for, named above the fields. */
  appName: string;
  customerId: string;
  customerName: string;
  environment: "uat" | "prod";
  missing: DeployMissing;
  /** The settings are stored — the page reads the matrix again and deploys. */
  onSaved: () => Promise<void>;
  /** DEV-673 — Dedo's proposed values were taken: the page reads the row again; nothing is deployed. */
  onProposalApplied: () => void;
}) {
  const navigate = useNavigate();
  const setSelectedProject = useActiveContextStore((s) => s.setSelectedProject);
  const [values, setValues] = useState<Record<string, string>>({});
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [adminPassword, setAdminPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);

  const contract: CustomerSettingsContract = {
    settings: missing.settings.map((s) => ({
      ...s,
      required: true,
      ...(s.switched_off ? { hint: "V PROD je vypnuté — hodnota sa uloží len pre PROD, UAT si nechá svoju." } : {}),
    })),
    problems: [],
    legacy_admin: false,
  };
  const entered = (key: string, kind: string) => ((kind === "customer_secret" ? secrets : values)[key] ?? "").trim();
  const complete =
    missing.settings.every((s) => entered(s.key, s.kind) !== "") && (!missing.admin_password || adminPassword !== "");
  const asks = missing.settings.length > 0 || missing.admin_password;

  async function save() {
    setBusy(true);
    setError(null);
    try {
      // The update replaces the customer's settings as a whole — what it has stays, what was missing is added.
      const of = (secret: boolean, prod: boolean) =>
        Object.fromEntries(
          missing.settings
            .filter((s) => (s.kind === "customer_secret") === secret && !!s.switched_off === prod)
            .map((s) => [s.key, entered(s.key, s.kind)]),
        );
      const [plain, hidden, plainProd, hiddenProd] = [of(false, false), of(true, false), of(false, true), of(true, true)];
      const current = (await listCustomers(projectSlug)).find((c) => c.id === customerId);
      await updateCustomer(customerId, {
        ...(Object.keys(plain).length > 0 ? { settings: { ...(current?.settings ?? {}), ...plain } } : {}),
        ...(Object.keys(hidden).length > 0 ? { secret_settings: hidden } : {}),
        // DEV-873: the PROD values are merged by the backend — only the ones switched off until now.
        ...(Object.keys(plainProd).length > 0 ? { settings_prod: plainProd } : {}),
        ...(Object.keys(hiddenProd).length > 0 ? { secret_settings_prod: hiddenProd } : {}),
        ...(missing.admin_password ? { secret: adminPassword } : {}),
      });
      await onSaved();
    } catch (e: unknown) {
      setError(humanizeApiError(e, "Nastavenia zákazníka sa nepodarilo uložiť"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      aria-label="Čo zákazníkovi chýba pred nasadením"
      className="mt-2 space-y-2 rounded-lg border border-[var(--color-state-warning-fg)]/40 bg-[var(--color-state-warning-bg)] p-3 text-xs"
    >
      {missing.said.map((sentence) => (
        <p key={sentence} className="text-[var(--color-state-warning-fg)]">
          {sentence}
        </p>
      ))}
      {missing.apps.map((app) => (
        <button
          key={app.slug}
          type="button"
          onClick={() => {
            setSelectedProject({ slug: app.slug, name: app.name });
            navigate(`/${environment}`);
          }}
          className="mr-2 rounded-md border border-[var(--color-border-strong)] px-2 py-1 text-[var(--color-text-primary)]"
        >
          Otvoriť {app.name} — {environment === "prod" ? "PROD" : "UAT"}
        </button>
      ))}
      {asks && (
        <>
          {/* DEV-673 — values Dedo proposes for this customer: taken, the row reads the matrix again. */}
          <DedoSettingsProposalBar customerId={customerId} onApplied={() => onProposalApplied()} />
          {missing.admin_password && (
            <SecretInput
              label={ADMIN_PASSWORD_LABEL}
              value={adminPassword}
              onChange={setAdminPassword}
              stored={false}
              newPlaceholder="zadaj heslo"
              className={INPUT}
            />
          )}
          <CustomerSettingsFields
            app={appName}
            customer={customerName}
            contract={contract}
            values={values}
            onValue={(key, value) => setValues((prev) => ({ ...prev, [key]: value }))}
            secrets={secrets}
            onSecret={(key, value) => setSecrets((prev) => ({ ...prev, [key]: value }))}
            storedSecrets={[]}
          />
          <button
            type="button"
            disabled={busy || !complete}
            onClick={() => void save()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-primary-500 disabled:opacity-50"
          >
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
            {missing.apps.length > 0 ? "Uložiť nastavenia" : "Uložiť a nasadiť"}
          </button>
        </>
      )}
      <ErrorNote error={error} />
    </section>
  );
}
