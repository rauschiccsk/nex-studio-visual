import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { FolderOpen, Loader2, Plus, Trash2, KeyRound, Pencil } from "lucide-react";

import {
  listCustomers,
  createCustomer,
  updateCustomer,
  deleteCustomer,
  getCustomerSettingsContract,
  listProdMachines,
  revealCustomerSecret,
} from "@/services/api/customers";
import { ApiError } from "@/services/api";
import { humanizeApiError } from "@/services/apiError";
import { draftKey, useDraft } from "@/hooks/useDraft";
import { useActiveContextStore } from "@/store/activeContextStore";
import CustomerSettingsFields from "@/components/customers/CustomerSettingsFields";
import DedoSettingsProposalBar from "@/components/customers/DedoSettingsProposalBar";
import SecretInput from "@/components/customers/SecretInput";
import { isAdminAccount } from "@/services/permissions";
import { useAuthStore } from "@/store/authStore";
import { customerSettings, missingRequired, prodKeys, prodPayload, switchedOffRequired } from "@/lib/customerSettings";
import type { CustomerRead, CustomerSettingsContract, ProdMachine } from "@/types/customer";
import { ADMIN_PASSWORD_LABEL } from "@/types/customer";

/**
 * The shape the deploy path can actually use. `deploy._customer_dir_slug` derives a customer's instance
 * directory / Traefik host from `(subdomain or slug).lower()` and `validate_uat_slug` enforces exactly this
 * pattern on it. The form used to accept anything (only a length limit + a trim), so `andros s.r.o.` was taken
 * happily here and rejected days later as a failed deploy. Same rule, enforced next to the keyboard.
 */
const INSTANCE_LABEL_RE = /^[a-z0-9][a-z0-9-]*$/;

/** Always-visible rule under the field — teaches the shape while typing, not after a failed deploy. */
const INSTANCE_LABEL_HINT = "Len malé písmená a-z, číslice 0-9 a spojovník (-); na začiatku písmeno alebo číslica.";

/** The full Slovak rule, shown when the typed value cannot be used. Mirrors the backend 422 message. */
function instanceLabelError(fieldLabel: string): string {
  return (
    `${fieldLabel} smie obsahovať len malé písmená a-z, číslice 0-9 a spojovník (-) a musí začínať písmenom ` +
    `alebo číslicou (napr. „andros-sk“). Medzery, bodky, podčiarkovníky ani diakritika povolené nie sú.`
  );
}

/** True when a non-empty value would be refused by the deploy path (empty = "not filled in yet", not an error). */
function isInstanceLabelInvalid(value: string): boolean {
  const trimmed = value.trim();
  return trimmed.length > 0 && !INSTANCE_LABEL_RE.test(trimmed);
}

/**
 * Zákazníci — the per-project customer registry (CR-V2-025, design §3.2).
 *
 * Project-scoped: lists the pinned project's customers and adds new ones via a
 * single form. Internal apps register ICC s.r.o. through this same form — there
 * is no internal/external branch in the UI.
 *
 * Identifiers (audit fix): "Skratka" / "Subdoména" are the customer's deploy identity — the instance
 * directory, Traefik host and instance slug are all derived from `(subdomain or slug).lower()`. The form
 * therefore enforces the very pattern the deploy path enforces, so a space / dot / underscore is caught
 * while typing instead of days later as a failed deploy.
 *
 * Secret handling (CLAUDE.md §4/§5, OQ-5): a secret typed here goes to the backend credentials store; no answer of
 * the create, update or list routes ever carries it back. The list shows only a "secret recorded" badge derived from
 * `has_secret`. DEV-437: a stored secret reads as asterisks and only the Administrator (the `admin` account) may show
 * it with the eye — one secret, on that click, recorded by the cockpit (the Director, 19.11.2026).
 */
export default function CustomersPage() {
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const selectedProject = useActiveContextStore((s) => s.selectedProject);
  const slug = selectedProject?.slug;

  const [items, setItems] = useState<CustomerRead[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [customerSlug, setCustomerSlug] = useState("");
  const [subdomain, setSubdomain] = useState("");
  const [integrations, setIntegrations] = useState("");
  const [notes, setNotes] = useState("");
  // DEV-274: where the customer's PROD runs — "" = this machine; the choices come from the cockpit's list.
  // DEV-1000: null = not chosen yet — a new customer is offered the cockpit's default machine (MAGER), whenever the list
  // arrives; an edited customer shows its own.
  const [prodHost, setProdHost] = useState<string | null>(null);
  const [machines, setMachines] = useState<ProdMachine[]>([]);
  const offeredMachine = prodHost ?? machines.find((m) => m.default)?.value ?? "";
  // DEV-395: the language the customer's installations start in — "" = the app's main language; offered only for an
  // app that speaks more than Slovak (the project's languages come with what the app asks of each customer).
  const [language, setLanguage] = useState("");
  const [secret, setSecret] = useState("");
  // DEV-72: what the app asks of each customer (its `.env.example` markers) and what the form holds for them.
  // `null` = not known yet. DEV-164: a request that failed is said (`contractError`) — 22.10.2026 a 500 here showed a
  // form without a single field of the app's, and the deploy kept asking for a setting the Manažér could not find.
  const [contract, setContract] = useState<CustomerSettingsContract | null>(null);
  const [contractError, setContractError] = useState<string | null>(null);
  const [settingValues, setSettingValues] = useState<Record<string, string>>({});
  const [secretValues, setSecretValues] = useState<Record<string, string>>({});
  // DEV-873: the customer's own PROD values — which settings have one in the form, the plain values ("" = switched off
  // in PROD), the secrets typed now and the secrets whose stored PROD value the form keeps.
  const [prodOpen, setProdOpen] = useState<string[]>([]);
  const [prodValues, setProdValues] = useState<Record<string, string>>({});
  const [prodSecrets, setProdSecrets] = useState<Record<string, string>>({});
  const [prodStoredSecrets, setProdStoredSecrets] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  // obs #6: when non-null the form is in EDIT mode for this customer (submits via updateCustomer/PATCH
  // instead of createCustomer/POST); null = add mode.
  const [editingCustomerId, setEditingCustomerId] = useState<string | null>(null);
  // DEV-32: half-written notes about a customer survive leaving the screen — one draft for a new customer, one per
  // edited customer; a successful save forgets it. (The integrations field may carry access details — no draft.)
  const notesDraft = useDraft(draftKey(`zakaznik-poznamky.${editingCustomerId ?? "novy"}`, slug));
  useEffect(() => {
    if (showForm && notesDraft.text) setNotes(notesDraft.text);
  }, [showForm, notesDraft.text]);

  const load = useCallback(() => {
    if (!slug) return;
    setLoading(true);
    setLoadError(null);
    listCustomers(slug)
      .then(setItems)
      .catch((err) => {
        if (err instanceof ApiError) {
          setLoadError(humanizeApiError(err, "Načítanie zlyhalo").message);
        } else {
          setLoadError("Sieťová chyba pri načítavaní zákazníkov.");
        }
      })
      .finally(() => setLoading(false));
  }, [slug]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    let alive = true;
    listProdMachines()
      .then((m) => alive && setMachines(m))
      .catch(() => alive && setMachines([]));
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (!slug) return;
    let alive = true;
    setContractError(null);
    getCustomerSettingsContract(slug)
      .then((c) => alive && setContract(c))
      .catch((err) => {
        if (!alive) return;
        setContract(null);
        setContractError(err instanceof ApiError ? humanizeApiError(err, "Načítanie zlyhalo").message : "sieťová chyba");
      });
    return () => {
      alive = false;
    };
  }, [slug]);

  // The initial admin password is the admin password only for an app that reads it (ADMIN_INITIAL_PASSWORD); for any other
  // it would be stored and never used, so it is not offered. Not loaded yet → offered, as before DEV-72; failed to
  // load → not offered: the form says it does not know what the app asks (DEV-164).
  const offersLegacySecret = contractError === null && (contract === null || contract.legacy_admin);
  // DEV-437: the eye on a stored secret — the Administrator only, and only for a customer that already exists.
  const reveal =
    isAdminAccount(user) && editingCustomerId
      ? (key: string) => revealCustomerSecret(editingCustomerId, key).then((r) => r.value)
      : undefined;
  const appLanguages = contract?.languages ?? [];

  function resetForm() {
    setName("");
    setCustomerSlug("");
    setSubdomain("");
    setIntegrations("");
    setNotes("");
    setProdHost(null);
    setLanguage("");
    setSecret("");
    setSettingValues({});
    setSecretValues({});
    setProdOpen([]);
    setProdValues({});
    setProdSecrets({});
    setProdStoredSecrets([]);
    setFormError(null);
    setEditingCustomerId(null);
  }

  /** DEV-873 — „Iná hodnota pre PROD“ opens a PROD value; „Rovnaká ako v UAT“ drops it, a stored secret included. */
  function openProd(key: string, open: boolean) {
    const without = <T,>(map: Record<string, T>) => Object.fromEntries(Object.entries(map).filter(([k]) => k !== key));
    setProdOpen((keys) => (open ? [...keys.filter((k) => k !== key), key] : keys.filter((k) => k !== key)));
    if (!open) {
      setProdValues(without);
      setProdSecrets(without);
      setProdStoredSecrets((keys) => keys.filter((k) => k !== key));
    }
  }

  // obs #6: load an existing customer's fields into the form and switch it to edit mode. The secret is
  // write-only (never echoed back by the API) so it is intentionally left BLANK — leaving it blank on submit
  // keeps the stored secret unchanged; typing a value rotates it.
  function startEdit(c: CustomerRead) {
    setEditingCustomerId(c.id);
    setName(c.name);
    // Lowercased on load too: a legacy row saved before the rule existed (e.g. `ANDROS`) must stay EDITABLE —
    // it loads in its canonical form and saves back canonical, instead of tripping its own validation.
    setCustomerSlug(c.slug.toLowerCase());
    setSubdomain((c.subdomain ?? "").toLowerCase());
    setIntegrations(c.integrations ? JSON.stringify(c.integrations, null, 2) : "");
    setNotes(c.notes ?? "");
    setProdHost(c.prod_host ?? "");
    setLanguage(c.language ?? "");
    setSecret("");
    setSettingValues({ ...(c.settings ?? {}) });
    setSecretValues({});
    setProdOpen(prodKeys(c));
    setProdValues({ ...(c.settings_prod ?? {}) });
    setProdSecrets({});
    setProdStoredSecrets(c.secret_settings_prod_set ?? []);
    setFormError(null);
    setShowForm(true);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!slug) return;
    setFormError(null);

    // Refuse deploy-hostile identifiers HERE — the same pattern the deploy path enforces. Without this the
    // save succeeded and the mistake resurfaced days later as a failed deploy, with nothing pointing back
    // to this form.
    if (isInstanceLabelInvalid(customerSlug)) {
      setFormError(instanceLabelError("Skratka"));
      return;
    }
    if (isInstanceLabelInvalid(subdomain)) {
      setFormError(instanceLabelError("Subdoména"));
      return;
    }

    let integrationsParsed: Record<string, unknown> | null = null;
    if (integrations.trim()) {
      try {
        integrationsParsed = JSON.parse(integrations);
      } catch {
        setFormError("Integrácie musia byť platný JSON (alebo prázdne).");
        return;
      }
    }

    setSubmitting(true);
    const payload = {
      name: name.trim(),
      slug: customerSlug.trim(),
      subdomain: subdomain.trim() || null,
      integrations: integrationsParsed,
      notes: notes.trim() || null,
      prod_host: offeredMachine,
      // DEV-395: sent only where the app speaks more than Slovak — elsewhere there is nothing to choose.
      ...(appLanguages.length > 0 ? { language } : {}),
      // Write-only: a blank secret sends null, which the PATCH treats as "leave the stored secret unchanged"
      // (the backend skips null fields) — so editing never wipes an existing secret; a typed value rotates it.
      secret: secret ? secret : null,
      // DEV-72: every plain setting the app asks for (an empty one is removed); only the secrets typed in now.
      ...(customerSettings(contract).length > 0
        ? {
            settings: Object.fromEntries(
              customerSettings(contract)
                .filter((s) => s.kind === "customer")
                .map((s) => [s.key, (settingValues[s.key] ?? "").trim()]),
            ),
            secret_settings: Object.fromEntries(Object.entries(secretValues).filter(([, v]) => v)),
            // DEV-873: the PROD values of their own, merged by the backend.
            ...prodPayload(
              contract,
              { open: prodOpen, values: prodValues, secrets: prodSecrets, storedSecrets: prodStoredSecrets },
              items.find((c) => c.id === editingCustomerId),
            ),
          }
        : {}),
    };
    try {
      if (editingCustomerId) {
        await updateCustomer(editingCustomerId, payload);
      } else {
        await createCustomer(slug, payload);
      }
      notesDraft.clear();
      resetForm();
      setShowForm(false);
      load();
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409) {
          // Two shapes of conflict, two different fixes: a taken slug vs. two customers resolving to ONE
          // instance directory (same subdomain, or a subdomain equal to another customer's skratka).
          setFormError(
            /instance directory/i.test(err.message ?? "")
              ? "Iný zákazník projektu už používa tú istú subdoménu (alebo skratku) — obaja by skončili v jednom priečinku inštancie. Zvoľ inú subdoménu."
              : "Zákazník s touto skratkou už v projekte existuje.",
          );
        } else if (err.status === 403) {
          setFormError("Pridanie zákazníka je dostupné len pre rolu Manažér.");
        } else {
          setFormError(humanizeApiError(err, "Uloženie zlyhalo").message);
        }
      } else {
        setFormError("Sieťová chyba pri ukladaní.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(c: CustomerRead) {
    if (!window.confirm(`Odstrániť zákazníka ${c.name}? Odstráni sa aj jeho uložené inicializačné heslo administrátora.`)) return;
    setLoadError(null);
    try {
      await deleteCustomer(c.id);
      load();
    } catch (err) {
      // Audit Theme 2: the delete used to swallow the error and reload → the customer reappeared with NO
      // feedback (the manager couldn't tell it failed or why). Surface the reason instead of silently reloading.
      setLoadError(humanizeApiError(err, `Zákazníka „${c.name}" sa nepodarilo odstrániť`).message);
    }
  }

  // No project pinned — project-scoped page, mirror the Vývoj empty state.
  if (!selectedProject) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 p-6 text-center">
        <FolderOpen className="h-10 w-10 text-[var(--color-text-muted)]" />
        <h2 className="text-sm font-semibold text-[var(--color-text-secondary)]">Nemáš vybraný projekt</h2>
        <p className="max-w-md text-xs text-[var(--color-text-muted)]">
          Zákazníci sú viazaní na projekt. Otvor <span className="font-mono">Projekty</span> a pripni projekt.
        </p>
        <button
          onClick={() => navigate("/projects")}
          className="rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500"
        >
          Otvoriť Projekty
        </button>
      </div>
    );
  }

  return (
    <div className="p-6">
      <div className="mb-1 flex items-center justify-between">
        <h1 className="text-base font-bold text-[var(--color-text-primary)]">Zákazníci</h1>
        <button
          aria-expanded={showForm}
          onClick={() => {
            resetForm();
            setShowForm((v) => !v);
          }}
          className="flex items-center gap-1.5 rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500"
        >
          <Plus className="h-3.5 w-3.5" /> Pridať zákazníka
        </button>
      </div>
      <p className="mb-4 text-xs text-[var(--color-text-muted)]">
        Register zákazníkov projektu <span className="text-[var(--color-text-secondary)]">{selectedProject.name}</span>.
        Každý zákazník beží na vlastnej UAT + PROD inštancii. Interné aplikácie pridaj ako{" "}
        <span className="font-mono">ICC s.r.o.</span> cez ten istý formulár.
      </p>

      {/* Add form */}
      {showForm && (
        <form
          onSubmit={handleSubmit}
          className="mb-5 space-y-3 rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)] p-4"
        >
          <div className="text-xs font-semibold text-[var(--color-text-secondary)]">
            {editingCustomerId ? "Upraviť zákazníka" : "Nový zákazník"}
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <label className="block text-xs">
              <span className="text-[var(--color-text-secondary)]">Názov *</span>
              <input
                spellCheck={false}
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                placeholder="ICC s.r.o."
                className="mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-sm text-[var(--color-text-primary)]"
              />
            </label>
            <label className="block text-xs">
              <span className="text-[var(--color-text-secondary)]">Skratka *</span>
              <input
                spellCheck={false}
                value={customerSlug}
                // Lowercased as typed: the instance directory is `(subdomain or slug).lower()`, so what is
                // stored is what gets deployed — no silent difference between the two.
                onChange={(e) => setCustomerSlug(e.target.value.toLowerCase())}
                required
                placeholder="icc"
                aria-invalid={isInstanceLabelInvalid(customerSlug) || undefined}
                className="mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-sm font-mono text-[var(--color-text-primary)]"
              />
              {isInstanceLabelInvalid(customerSlug) ? (
                <span className="mt-1 block text-[11px] text-[var(--color-state-error-fg)]">
                  {instanceLabelError("Skratka")}
                </span>
              ) : (
                <span className="mt-1 block text-[11px] text-[var(--color-text-muted)]">{INSTANCE_LABEL_HINT}</span>
              )}
            </label>
            <label className="block text-xs">
              <span className="text-[var(--color-text-secondary)]">Subdoména</span>
              <input
                spellCheck={false}
                value={subdomain}
                onChange={(e) => setSubdomain(e.target.value.toLowerCase())}
                placeholder="icc"
                aria-invalid={isInstanceLabelInvalid(subdomain) || undefined}
                className="mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-sm font-mono text-[var(--color-text-primary)]"
              />
              {isInstanceLabelInvalid(subdomain) ? (
                <span className="mt-1 block text-[11px] text-[var(--color-state-error-fg)]">
                  {instanceLabelError("Subdoména")}
                </span>
              ) : (
                <span className="mt-1 block text-[11px] text-[var(--color-text-muted)]">
                  Prázdne = použije sa skratka. {INSTANCE_LABEL_HINT}
                </span>
              )}
            </label>
            {machines.length > 0 && (
              <label className="block text-xs">
                <span className="text-[var(--color-text-secondary)]">Ostrý stroj (PROD)</span>
                <select
                  value={offeredMachine}
                  onChange={(e) => setProdHost(e.target.value)}
                  className="mt-1 w-full sm:w-auto sm:max-w-md rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-sm text-[var(--color-text-primary)]"
                >
                  {machines.map((m) => (
                    <option key={m.value} value={m.value}>
                      {m.label}
                    </option>
                  ))}
                </select>
                <span className="mt-1 block text-[11px] text-[var(--color-text-muted)]">
                  Kam NEX Studio Visual nasadí PROD tohto zákazníka. Zmena nič nepresunie — inštalácia na pôvodnom stroji ostáva,
                  kým ju niekto neodstráni.
                </span>
              </label>
            )}
            {appLanguages.length > 0 && (
              <label className="block text-xs">
                <span className="text-[var(--color-text-secondary)]">Jazyk inštalácie</span>
                <select
                  value={language}
                  onChange={(e) => setLanguage(e.target.value)}
                  className="mt-1 w-full sm:w-auto sm:max-w-md rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-sm text-[var(--color-text-primary)]"
                >
                  <option value="">Hlavný jazyk aplikácie ({appLanguages[0]?.label})</option>
                  {appLanguages.map((l) => (
                    <option key={l.code} value={l.code}>
                      {l.label}
                    </option>
                  ))}
                </select>
                <span className="mt-1 block text-[11px] text-[var(--color-text-muted)]">
                  Jazyk, ktorým aplikácia u tohto zákazníka hovorí, kým si človek nevyberie svoj. Platí od najbližšieho
                  nasadenia.
                </span>
              </label>
            )}
            {offersLegacySecret && (
              <label className="block text-xs">
                <span className="text-[var(--color-text-secondary)]">{ADMIN_PASSWORD_LABEL}</span>
                <SecretInput
                  key={editingCustomerId ?? "new"}
                  value={secret}
                  onChange={setSecret}
                  stored={!!items.find((c) => c.id === editingCustomerId)?.has_secret}
                  newPlaceholder="uloží sa bezpečne"
                  reveal={reveal ? () => reveal("ADMIN_INITIAL_PASSWORD") : undefined}
                  label={ADMIN_PASSWORD_LABEL}
                  className="mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-sm text-[var(--color-text-primary)]"
                />
                <span className="mt-1 block text-[11px] text-[var(--color-text-muted)]">
                  Heslo, s ktorým aplikácia pri inštalácii založí účet admin, keď správcu ešte nemá; správca si ho pri
                  prvom prihlásení zmení. Platí len pre tento projekt. Uloží sa bezpečne; zobraziť ho môže len Administrátor.
                </span>
              </label>
            )}
          </div>
          {contractError !== null && (
            <p role="alert" className="text-[11px] text-[var(--color-state-error-fg)]">
              Nastavenia, ktoré aplikácia pýta od zákazníka, sa nepodarilo načítať ({contractError}). Kým sa nenačítajú,
              nedajú sa tu vyplniť a nasadenie, ktoré ich potrebuje, sa nespustí. Obnov stránku; keď chyba trvá, je v
              NEX Studio Visual.
            </p>
          )}
          {/* DEV-673 — values Dedo proposes for this customer, taken with one click. */}
          {editingCustomerId && (
            <DedoSettingsProposalBar
              key={`proposal-${editingCustomerId}`}
              customerId={editingCustomerId}
              onApplied={(c) => {
                setSettingValues((v) => ({ ...v, ...(c.settings ?? {}) }));
                setItems((list) => list.map((x) => (x.id === c.id ? c : x)));
              }}
            />
          )}
          <CustomerSettingsFields
            key={editingCustomerId ?? "new"}
            app={selectedProject.name}
            customer={name}
            onReveal={reveal}
            contract={contract}
            values={settingValues}
            onValue={(key, value) => setSettingValues((v) => ({ ...v, [key]: value }))}
            secrets={secretValues}
            onSecret={(key, value) => setSecretValues((v) => ({ ...v, [key]: value }))}
            storedSecrets={items.find((c) => c.id === editingCustomerId)?.secret_settings_set ?? []}
            prod={{
              open: prodOpen,
              onOpen: openProd,
              values: prodValues,
              onValue: (key, value) => setProdValues((v) => ({ ...v, [key]: value })),
              secrets: prodSecrets,
              onSecret: (key, value) => setProdSecrets((v) => ({ ...v, [key]: value })),
              storedSecrets: prodStoredSecrets,
            }}
          />
          <label className="block text-xs">
            <span className="text-[var(--color-text-secondary)]">Integrácie (JSON, voliteľné)</span>
            <textarea
              data-no-draft="nastavenie integrácií môže niesť prístupové údaje — v prehliadači sa neukladá"
              spellCheck={false}
              value={integrations}
              onChange={(e) => setIntegrations(e.target.value)}
              rows={2}
              placeholder='{"erp": "nex-genesis"}'
              className="mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 font-mono text-xs text-[var(--color-text-primary)]"
            />
          </label>
          <label className="block text-xs">
            <span className="text-[var(--color-text-secondary)]">Poznámka</span>
            <textarea
              data-draft="zakaznik-poznamky"
              lang="sk"
              spellCheck={false}
              value={notes}
              onChange={(e) => {
                setNotes(e.target.value);
                const original = items.find((c) => c.id === editingCustomerId)?.notes ?? "";
                notesDraft.setText(e.target.value === original ? "" : e.target.value);
              }}
              rows={2}
              className="mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-xs text-[var(--color-text-primary)]"
            />
          </label>

          {formError && (
            <div className="rounded bg-[var(--color-state-error-bg)] px-3 py-2 text-xs text-[var(--color-state-error-fg)]">
              {formError}
            </div>
          )}

          <div className="flex items-center gap-2">
            <button
              type="submit"
              disabled={submitting || !name.trim() || !customerSlug.trim()}
              className="flex items-center gap-1.5 rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500 disabled:opacity-40"
            >
              {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />} Uložiť
            </button>
            <button
              type="button"
              onClick={() => {
                resetForm();
                setShowForm(false);
              }}
              className="rounded-lg border border-[var(--color-border-default)] px-3 py-1.5 text-xs text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]"
            >
              Zrušiť
            </button>
          </div>
        </form>
      )}

      {/* List */}
      {loading ? (
        <div className="flex items-center gap-2 py-12 text-sm text-[var(--color-text-muted)]">
          <Loader2 className="h-4 w-4 animate-spin" /> Načítavam…
        </div>
      ) : loadError ? (
        <div className="rounded-lg bg-[var(--color-state-error-bg)] px-3 py-2 text-sm text-[var(--color-state-error-fg)]">
          {loadError}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)] p-6 text-center text-sm text-[var(--color-text-muted)]">
          Zatiaľ žiadni zákazníci. Pridaj prvého cez „Pridať zákazníka“.
        </div>
      ) : (
        <div className="divide-y divide-[var(--color-border-default)] overflow-hidden rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)]">
          {items.map((c) => (
            <div key={c.id} className="flex items-center justify-between gap-3 p-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                  <span className="font-medium text-[var(--color-role-name,var(--color-text-primary))]">{c.name}</span>
                  <span className="font-mono text-xs text-[var(--color-role-code,var(--color-text-muted))]">{c.slug}</span>
                  {c.has_secret && offersLegacySecret && (
                    <span className="flex items-center gap-1 rounded bg-[var(--color-surface)] px-1.5 py-0.5 text-[10px] text-[var(--color-text-muted)]">
                      <KeyRound className="h-3 w-3" /> inicializačné heslo uložené
                    </span>
                  )}
                </div>
                {missingRequired(contract, c.settings ?? {}, c.secret_settings_set ?? []).length > 0 && (
                  <div className="mt-0.5 text-[11px] text-[var(--color-state-warning-fg)]">
                    Pred nasadením doplň: {missingRequired(contract, c.settings ?? {}, c.secret_settings_set ?? []).join("; ")}
                  </div>
                )}
                {switchedOffRequired(contract, c).length > 0 && (
                  <div className="mt-0.5 text-[11px] text-[var(--color-state-warning-fg)]">
                    V PROD vypnuté povinné nastavenia — PROD sa bez nich nenasadí: {switchedOffRequired(contract, c).join("; ")}
                  </div>
                )}
                {c.subdomain && (
                  <div className="mt-0.5 font-mono text-[11px] text-[var(--color-role-code,var(--color-text-muted))]">{c.subdomain}</div>
                )}
                <div className="mt-0.5 text-[11px] text-[var(--color-text-muted)]">PROD na stroji {c.prod_machine}</div>
              </div>
              <div className="flex flex-shrink-0 items-center gap-1">
                <button
                  onClick={() => startEdit(c)}
                  title="Upraviť zákazníka"
                  className="rounded p-1.5 text-[var(--color-text-muted)] hover:bg-[var(--color-surface)] hover:text-[var(--color-text-primary)]"
                >
                  <Pencil className="h-4 w-4" />
                </button>
                <button
                  onClick={() => handleDelete(c)}
                  title="Odstrániť zákazníka"
                  className="rounded p-1.5 text-[var(--color-text-muted)] hover:bg-[var(--color-state-error-bg)] hover:text-[var(--color-state-error-fg)]"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
