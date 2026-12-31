/**
 * TypeScript type definitions for the Customers domain (v2.0.0, CR-V2-025).
 *
 * The per-project customer registry (design §3.2 "Zákazníci"). Each customer
 * runs the app on its own UAT + PROD instance / DB / data.
 *
 * Secret handling (CLAUDE.md §4/§5, OQ-5): the `secret` field is WRITE-ONLY —
 * it appears only on the create / update payloads and is routed to the backend
 * credentials store. The read shape (`CustomerRead`) carries NO secret, only a
 * `has_secret` boolean, so the value is never echoed back to the browser.
 */

export interface CustomerRead {
  id: string;
  project_id: string;
  name: string;
  slug: string;
  subdomain: string | null;
  integrations: Record<string, unknown> | null;
  notes: string | null;
  /** DEV-274: the machine the customer's PROD runs on — "" = this machine. */
  prod_host: string;
  /** DEV-274: that machine as the screen names it (ANDROS, MAGER). */
  prod_machine: string;
  /** DEV-395: the language the customer's installations start in — "" = the app's main language. */
  language?: string;
  has_secret: boolean;
  /** DEV-72: values of the settings the app marks `@customer`. */
  settings: Record<string, string>;
  /** DEV-72: which `@customer-secret` settings have a stored value — names only, never the value. */
  secret_settings_set: string[];
  /** DEV-873: the customer's own PROD values of `@customer` settings — "" = switched off in PROD; a setting not here
   *  has the same value in PROD as in UAT. */
  settings_prod?: Record<string, string>;
  /** DEV-873: the `@customer-secret` settings with a PROD value of their own stored — names only. */
  secret_settings_prod_set?: string[];
  /** DEV-873: the `@customer-secret` settings switched off in PROD — names only. */
  secret_settings_prod_off?: string[];
  created_at: string;
  updated_at: string;
}

/** DEV-72: one setting an app marks in its `.env.example`. */
export interface CustomerSetting {
  key: string;
  /** `public_url_admin` — a Web project's administration address (DEV-164). `public_ingress` — the narrow public
   *  entry; its label is the path prefix that goes out (DEV-409). */
  /** DEV-585: `app_url` / `app_secret` — written by NEX Studio Visual from another app of the same customer. */
  kind: "customer" | "customer_secret" | "public_url" | "public_url_admin" | "public_ingress" | "app_url" | "app_secret";
  required: boolean;
  /** What the manager is told about it — the app's own words. */
  label: string;
  /** DEV-672 — the group it stands in (`# @group`) and its one sentence (`# @hint`); empty when the app names none. */
  group?: string;
  hint?: string;
  /** DEV-672 — `false` when the app gave no name of its own and `label` is the variable itself. */
  labelled?: boolean;
  /** DEV-1073 — the part of the test bank of UAT NEX Studio Visual writes into it in UAT (`# @uat-bank`); empty for any
   *  other — the customer's value then holds only in PROD. */
  uat_bank?: string;
}

/** DEV-72: what a project asks of each customer. */
export interface CustomerSettingsContract {
  settings: CustomerSetting[];
  /** Markers that mean nothing (misspelt, misplaced) — the deploy refuses until they are fixed. */
  problems: string[];
  /** The app takes its `admin` password from the customer's „Inicializačné heslo administrátora“ (ADMIN_INITIAL_PASSWORD). */
  legacy_admin: boolean;
  /** DEV-395: the languages the app speaks, the main one first — empty when there is nothing to choose. */
  languages?: { code: string; label: string }[];
}

export interface CustomerCreate {
  name: string;
  slug: string;
  subdomain?: string | null;
  integrations?: Record<string, unknown> | null;
  notes?: string | null;
  /** DEV-274: the machine PROD runs on — "" = this machine. */
  prod_host?: string | null;
  /** DEV-395: the installations' starting language — "" = the app's main language. */
  language?: string | null;
  /** Write-only — handed to the credentials store; never returned. */
  secret?: string | null;
  settings?: Record<string, string> | null;
  /** Write-only — kept in the credentials store; never returned. */
  secret_settings?: Record<string, string> | null;
  /** DEV-873: PROD values of their own, merged — a value sets it, "" switches the setting off in PROD, null takes it
   *  away (the same as UAT); settings not named keep what they have. */
  settings_prod?: Record<string, string | null> | null;
  /** DEV-873: write-only PROD secrets, merged like `settings_prod`; never returned. */
  secret_settings_prod?: Record<string, string | null> | null;
}

export interface CustomerUpdate {
  name?: string;
  slug?: string;
  subdomain?: string | null;
  integrations?: Record<string, unknown> | null;
  notes?: string | null;
  /** DEV-274: the machine PROD runs on — "" = this machine; omitted = unchanged. */
  prod_host?: string | null;
  /** DEV-395: the installations' starting language — "" = the app's main language; omitted = unchanged. */
  language?: string | null;
  /** Write-only — rotates the stored secret; never returned. */
  secret?: string | null;
  /** Replaces the stored settings; an empty value removes one. */
  settings?: Record<string, string> | null;
  /** Write-only — only the given non-empty values change; the others stay. */
  secret_settings?: Record<string, string> | null;
  /** DEV-873: PROD values of their own, merged — a value sets it, "" switches the setting off in PROD, null takes it
   *  away (the same as UAT); settings not named keep what they have. */
  settings_prod?: Record<string, string | null> | null;
  /** DEV-873: write-only PROD secrets, merged like `settings_prod`; never returned. */
  secret_settings_prod?: Record<string, string | null> | null;
}

/** DEV-274: a machine a customer's PROD may run on — `value` is what `prod_host` stores ("" = this machine). */
export interface ProdMachine {
  value: string;
  label: string;
  /** DEV-1000: the machine a new customer's form offers first (MAGER). */
  default: boolean;
}

/**
 * DEV-300 — the customer's password the app founds its first administrator with, as a person reads it everywhere in
 * the cockpit (the backend says it in ``backend/services/env_contract.py``; a test keeps the two the same).
 */
export const ADMIN_PASSWORD_LABEL = "Inicializačné heslo administrátora";
