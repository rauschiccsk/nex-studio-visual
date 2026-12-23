/**
 * DEV-72 — which settings a project asks of each customer, and which a customer still lacks.
 *
 * DEV-873 — a setting may have its own value for PROD: what the form sends of it and which required setting is
 * switched off in PROD.
 */

import type { CustomerRead, CustomerSetting, CustomerSettingsContract } from "@/types/customer";

export function customerSettings(contract: CustomerSettingsContract | null): CustomerSetting[] {
  return (contract?.settings ?? []).filter((s) => s.kind === "customer" || s.kind === "customer_secret");
}

/** The required settings a customer has no value for — by the app's words. */
export function missingRequired(
  contract: CustomerSettingsContract | null,
  settings: Record<string, string>,
  storedSecrets: string[],
): string[] {
  return customerSettings(contract)
    .filter((s) => s.required)
    .filter((s) => (s.kind === "customer_secret" ? !storedSecrets.includes(s.key) : !settings[s.key]))
    .map((s) => s.label);
}

/** DEV-873 — the customer's own PROD values as the form holds them. */
export interface ProdForm {
  /** The settings that have a PROD value of their own in the form. */
  open: string[];
  /** Plain PROD values — "" = switched off in PROD. */
  values: Record<string, string>;
  /** Secret PROD values typed now — write-only. */
  secrets: Record<string, string>;
  /** Secrets whose stored PROD value the form keeps. */
  storedSecrets: string[];
}

/** DEV-873 — the settings that have a PROD value of their own on the customer (switched off ones too). */
export function prodKeys(customer: CustomerRead | undefined): string[] {
  return [
    ...Object.keys(customer?.settings_prod ?? {}),
    ...(customer?.secret_settings_prod_set ?? []),
    ...(customer?.secret_settings_prod_off ?? []),
  ];
}

/**
 * DEV-873 — what the form sends of the PROD values (the backend merges them): an opened setting its PROD value — "" is
 * the setting switched off in PROD; a secret only when typed, or "" when nothing is stored — and a setting the customer
 * had a PROD value for and the form closed `null`, the same value as in UAT again.
 */
export function prodPayload(
  contract: CustomerSettingsContract | null,
  form: ProdForm,
  customer: CustomerRead | undefined,
): { settings_prod: Record<string, string | null>; secret_settings_prod: Record<string, string | null> } {
  const had = prodKeys(customer);
  const settings_prod: Record<string, string | null> = {};
  const secret_settings_prod: Record<string, string | null> = {};
  for (const s of customerSettings(contract)) {
    const opened = form.open.includes(s.key);
    if (s.kind === "customer") {
      if (opened) settings_prod[s.key] = (form.values[s.key] ?? "").trim();
      else if (had.includes(s.key)) settings_prod[s.key] = null;
    } else if (opened) {
      const typed = form.secrets[s.key] ?? "";
      if (typed) secret_settings_prod[s.key] = typed;
      else if (!form.storedSecrets.includes(s.key)) secret_settings_prod[s.key] = "";
    } else if (had.includes(s.key)) {
      secret_settings_prod[s.key] = null;
    }
  }
  return { settings_prod, secret_settings_prod };
}

/** DEV-873 — the required settings switched off in PROD (an empty PROD value) — by the app's words. */
export function switchedOffRequired(contract: CustomerSettingsContract | null, customer: CustomerRead): string[] {
  return customerSettings(contract)
    .filter((s) => s.required)
    .filter((s) =>
      s.kind === "customer_secret"
        ? (customer.secret_settings_prod_off ?? []).includes(s.key)
        : customer.settings_prod?.[s.key] === "",
    )
    .map((s) => s.label);
}
