// UatSettingsDialog — DEV-929: a UAT tester changes what the customer's UAT installation gets of the app's settings.
//
// 25.12.2026 two cards of NEX Team Calendar needed the Plane address of the UAT changed and the installation deployed
// again; the tester was refused both and the Director did them by hand from a note. Director: „Súhlasím, chcem aby v
// UAT si mal právo všetko robiť. UAT je len testovcie prostredie.“
//
// Only the plain settings are changed and only the ones changed are sent: the server keeps for PROD the value it had
// (a setting without a PROD value of its own gets one), the secrets stay the Manažér's. The installation gets the new
// values at its next deploy — the dialog says so.
import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import CustomerSettingsFields from "@/components/customers/CustomerSettingsFields";
import { getCustomerSettingsContract, listCustomers, updateCustomer } from "@/services/api/customers";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import type { CustomerRead, CustomerSettingsContract } from "@/types/customer";

/** What the dialog says above the fields. @internal — exported for its test. */
export const UAT_SETTINGS_INTRO =
  "Zmeníš, čo dostane inštalácia UAT tohto zákazníka. PROD si ponechá doterajšie hodnoty — Manažér ich uvidí na karte " +
  "zákazníka ako vlastné hodnoty pre PROD. Inštalácia UAT nové hodnoty dostane pri ďalšom nasadení.";

interface UatSettingsDialogProps {
  projectSlug: string;
  appName: string;
  customerId: string;
  customerName: string;
  onClose: () => void;
  /** The values are stored — the page says so on the row and reads the matrix again. */
  onSaved: () => void;
}

export default function UatSettingsDialog({
  projectSlug,
  appName,
  customerId,
  customerName,
  onClose,
  onSaved,
}: UatSettingsDialogProps) {
  const [contract, setContract] = useState<CustomerSettingsContract | null>(null);
  const [customer, setCustomer] = useState<CustomerRead | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [loadError, setLoadError] = useState<HumanError | null>(null);
  const [error, setError] = useState<HumanError | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    Promise.all([getCustomerSettingsContract(projectSlug), listCustomers(projectSlug)])
      .then(([read, customers]) => {
        if (!live) return;
        const found = customers.find((c) => c.id === customerId) ?? null;
        setContract(read);
        setCustomer(found);
        setValues({ ...(found?.settings ?? {}) });
        if (!found) setLoadError({ message: "Tohto zákazníka už projekt nemá — obnov stránku." });
      })
      .catch((e: unknown) => live && setLoadError(humanizeApiError(e, "Nastavenia zákazníka sa nepodarilo načítať")));
    return () => {
      live = false;
    };
  }, [projectSlug, customerId]);

  const before = customer?.settings ?? {};
  const plainKeys = (contract?.settings ?? []).filter((s) => s.kind === "customer").map((s) => s.key);
  const changed = Object.fromEntries(
    plainKeys.filter((key) => (values[key] ?? "").trim() !== (before[key] ?? "").trim()).map((key) => [key, (values[key] ?? "").trim()]),
  );
  const anyChange = Object.keys(changed).length > 0;

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await updateCustomer(customerId, { settings: changed });
      onSaved();
    } catch (e: unknown) {
      setError(humanizeApiError(e, "Nastavenia UAT sa nepodarilo uložiť"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex overflow-y-auto bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="uat-settings-title"
    >
      <div className="m-auto w-full max-w-2xl rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-5 shadow-xl">
        <h2 id="uat-settings-title" className="text-sm font-semibold text-[var(--color-text-primary)]">
          Nastavenia UAT — <span className="text-[var(--color-role-name,currentColor)]">{customerName}</span>
        </h2>
        <p className="mt-2 text-xs text-[var(--color-text-secondary)]">{UAT_SETTINGS_INTRO}</p>
        <div className="mt-3">
          {loadError ? (
            <ErrorNote error={loadError} />
          ) : !contract || !customer ? (
            <div className="flex items-center gap-2 py-6 text-xs text-[var(--color-text-muted)]">
              <Loader2 className="h-4 w-4 animate-spin" /> Načítavam…
            </div>
          ) : (
            <CustomerSettingsFields
              app={appName}
              customer={customerName}
              contract={contract}
              values={values}
              onValue={(key, value) => setValues((prev) => ({ ...prev, [key]: value }))}
              secrets={{}}
              onSecret={() => {}}
              storedSecrets={customer.secret_settings_set}
              uatOnly
            />
          )}
        </div>
        <ErrorNote error={error} />
        <div className="mt-5 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-[var(--color-border-default)] px-3 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)]"
          >
            Zrušiť
          </button>
          <button
            type="button"
            onClick={() => void save()}
            disabled={busy || !anyChange}
            title={anyChange ? undefined : "Nič si nezmenil."}
            className="flex items-center gap-1.5 rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />} Uložiť pre UAT
          </button>
        </div>
      </div>
    </div>
  );
}
