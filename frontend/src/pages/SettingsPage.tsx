import { useCallback, useEffect, useMemo, useState } from "react";
import { PASSWORD_MIN_LENGTH } from "@/lib/passwordPolicy";
import {
  SettingsShell,
  SystemSettingsPanel,
  AgentsPanel,
  UsersPanel,
  MyAccountPanel,
  SessionsPanel,
  type SettingsKitConfig,
  type SettingsCategory,
  type UserFieldSchema,
  type AgentDraft,
  type UserFormData,
  type UserRead as KitUserRead,
  type UserSessionRead,
} from "nex-shared";
import {
  listUsersApi,
  createUserApi,
  updateUserApi,
  deleteUserApi,
  changePasswordApi,
} from "@/services/api/users";
import { updateMyProfileApi, telegramTestApi } from "@/services/api/auth";
import {
  listSystemSettingsApi,
  updateSystemSettingApi,
} from "@/services/api/systemSettings";
import {
  listAgentModelsApi,
  listUserAgentSettingsApi,
  upsertUserAgentSettingApi,
} from "@/services/api/userAgentSettings";
import {
  listUserSessionsApi,
  deleteUserSessionApi,
  type UserSessionListRow,
} from "@/services/api/userSessions";
import {
  AutonomyDialPanel,
  type MieraAutonomieLevel,
} from "@/components/settings/AutonomyDialPanel";
import { buildUsernameIndex } from "@/components/settings/sessionUsernames";
import { useAuthStore } from "@/store/authStore";
import { useUserLayoutStore } from "@/store/userLayoutStore";
import AccountColorPicker from "@/components/settings/AccountColorPicker";
import AgreementPanel from "@/components/settings/AgreementPanel";
import UatTesterPanel from "@/components/settings/UatTesterPanel";
import PlaneResponsiblePanel from "@/components/settings/PlaneResponsiblePanel";
import SettingsExtraSections from "@/components/settings/SettingsExtraSections";
import { ROLE_LABELS } from "@/components/cockpit/labels";
import { humanizeApiError } from "@/services/apiError";
import { modelOptionLabel } from "@/utils/modelLabel";
import type { UserRole, UserRead } from "@/types/user";
import type { SystemSettingRead } from "@/types/system_setting";
import type {
  AgentEffort,
  AgentModel,
  PipelineAgentRole,
} from "@/types/user_agent_setting";

// ─── Static config — the role-agnostic kit fed Studio-specific props ──────────
//
// SettingsPage is now a thin adapter (CR-NS-079): the look + logic live in the
// nex-shared SettingsKit (v0.9.0); this file owns ONLY data/IO (API calls +
// stores) and the Studio capability config. Zero behaviour change vs the old
// 813-line page — this is the vzor proof that the kit extraction is faithful.

// Agenti tab (CR-NS-040): per-role model/effort the cockpit applies at dispatch.
// Labels come from the canonical ROLE_LABELS (labels.ts, CR-NS-018) — single
// source of truth shared with the pipeline board, so role names never drift.
const AGENT_ROLES: { id: PipelineAgentRole; label: string }[] = [
  { id: "ai_agent", label: ROLE_LABELS.ai_agent },
  { id: "auditor", label: ROLE_LABELS.auditor },
  // ICCINT-167: Poradca — conversations about a project; default Opus, effort high.
  { id: "poradca", label: "Poradca" },
];

// Models are NOT listed here (ICCINT-167): the backend offers the families (`opus`, `sonnet`, `haiku`) and
// the version that last really ran on each — the cockpit never names a version, so a model roll needs no
// change in the application. See `listAgentModelsApi` / `modelOptionLabel`.

// The 5 levels `claude --effort` accepts (no ultracode — see CR-NS-040 policy).
const AGENT_EFFORTS: AgentEffort[] = ["low", "medium", "high", "xhigh", "max"];

// System-settings categories. Every key whose prefix matches one of `prefixes`
// is rendered under the category.
//
// ⚠️ A key matching NO prefix is NOT rendered at all — it is silently dropped.
// There is no trailing "Ostatné" bucket; this comment used to claim there was
// one and that cost an afternoon. `reserved_port_ranges` was returned by the
// API, had a label, a description and a default, and was unreachable from the
// UI for exactly this reason — so the port reservations that stop the cockpit
// handing out a neighbour's block could never be entered. When adding a
// setting, add its prefix here too, or it will not exist as far as the
// Manažér is concerned.
const SETTINGS_CATEGORIES: SettingsCategory[] = [
  {
    id: "poradca",
    label: "Poradca",
    description:
      "Koľko otázok Poradcu smie bežať naraz v celom NEX Studio Visual — všetky čerpajú z jedného predplatného ako stavby.",
    prefixes: ["poradca_"],
  },
  {
    id: "pipeline",
    label: "Priebeh / AI",
    description:
      "Timeouty pre Claude CLI (chat, generovanie dokumentácie, task plan) a limity kontextu pre AI prompty.",
    prefixes: ["claude_", "conversation_", "design_doc_"],
  },
  {
    id: "github",
    label: "GitHub",
    description:
      "Integrácia s GitHubom — cieľová organizácia a sieťové nastavenia volaní do GitHub API.",
    prefixes: ["github_"],
  },
  {
    id: "auth",
    label: "Autentifikácia",
    description: "JWT tokeny a súvisiace časové obmedzenia.",
    prefixes: ["access_token_"],
  },
  {
    id: "ports",
    label: "Rozsah portov",
    description:
      "Rozsah portov prideľovaných projektom, veľkosť per-project bloku a rozsahy vyhradené pre systémy " +
      "spravované mimo NEX Studio Visual. Zmena má dosah len na nové projekty.",
    prefixes: ["port_", "reserved_port_"],
  },
  {
    id: "paths",
    label: "Cesty a šablóny",
    description:
      "Defaultné šablóny pre ``source_path`` a KB cestu pri vytvorení projektu. ``{slug}`` sa nahradí slugom projektu.",
    prefixes: ["default_source_path", "default_kb_path"],
  },
  {
    id: "metrics",
    label: "Náklady (koeficient, mzdy)",
    description:
      "Jeden koeficient tokeny→minúty ľudskej práce (platí pre všetky fázy aj pre externé náklady) a " +
      "hodinová mzda za fázu a za externé náklady. Ceny modelov sa nezadávajú — NEX Studio Visual ich zistí z ťahov, " +
      "ktoré zaplatil Claude Code, a ukáže ich v Nákladoch aj s kurzom. " +
      "0 = nenastavené → údaj sa nezobrazí namiesto vymysleného čísla.",
    prefixes: ["metrics_"],
  },
  {
    id: "billing",
    label: "Fakturácia vývoja",
    description:
      "Sadzby, za ktoré účtujeme zákazníkovi dodaný vývoj podľa súpisu dodaných tokenov (Náklady → verzia): " +
      "kód a skúšky jednou sadzbou, dokumentácia vlastnou. Oprava chyby v dodanom kóde sa neúčtuje. " +
      "0 = nenastavené → súpis sa dá pozrieť, ale nie vydať.",
    prefixes: ["billing_"],
  },
];

// Role options drive BOTH the Users filter and the create/edit form. Order
// matters: the kit UserForm defaults to the first option → "shu", matching the
// old form's hardcoded default.
// Slovak label per USER account role (ri/ha/shu) — never the raw slug or the English "Director".
const USER_ROLE_LABELS: Record<string, string> = {
  ri: "Manažér",
  ha: "Medior",
  shu: "Junior",
};

const ROLE_OPTIONS: { value: string; label: string }[] = [
  { value: "shu", label: "Junior" },
  { value: "ha", label: "Medior" },
  { value: "ri", label: "Manažér" },
];

// Studio renders the full user field set; the password has no length limit, only empty is refused (DEV-720).
const USER_FIELD_SCHEMA: UserFieldSchema = {
  username: true,
  names: true,
  telegram: true,
  passwordMinLength: PASSWORD_MIN_LENGTH,
};

const SETTINGS_KIT_CONFIG: SettingsKitConfig = {
  // v4.0.50: "Moje konto" (self-service account) sits next to "Používatelia" (admin) — account management is
  // systematically IN Settings, not the sidebar. konto is visible to EVERY role (falls into the `: true`
  // branch below); users stays ri-only, sessions ha+.
  tabs: ["system", "agents", "konto", "users", "sessions"],
  labels: {
    system: "Systém",
    agents: "Agenti",
    konto: "Moje konto",
    users: "Používatelia",
    sessions: "Relácie",
  },
  // Sessions is admin/ha tooling — gated ha-or-above to match the backend's `require_ha_or_above` on
  // /api/v1/user-sessions. Používatelia (v4.0.32) is the admin user-management surface — ri-only, matching
  // the `require_ri_role` on every /api/v1/users endpoint (a non-admin saw an empty admin panel + a "Nový
  // používateľ" button the backend rejects; self-service lives in "Moje konto"). System + Agents stay open.
  tabVisibleForRole: (tab, role) =>
    tab === "sessions"
      ? role === "ri" || role === "ha"
      : tab === "users"
        ? role === "ri"
        : true,
};

function roleCls(role: string) {
  if (role === "ri") return "text-[var(--color-accent-text)]";
  if (role === "ha") return "text-[var(--color-status-success)]";
  return "text-[var(--color-status-warning)]";
}

// ─── Per-tab adapters ─────────────────────────────────────────────────────────
//
// SettingsShell mounts only the active tab's panel, so each adapter fires its
// data load on mount → lazy-first-load (matching the old page), while the
// page-level `loaded` guards keep it load-once across tab switches.

// The Miera autonómie dial (CR-V2-030 / SET-1) is the `miera_autonomie` system
// setting, but rendered as a dedicated 4-preset widget (not a raw text field), so
// it is split out of the generic SystemSettingsPanel here and surfaced via
// AutonomyDialPanel at the TOP of the Systém tab (matching design §4.6 ordering).
const MIERA_AUTONOMIE_KEY = "miera_autonomie";

function SystemTab({
  settings,
  loaded,
  loadError,
  canEdit,
  onLoad,
  onSave,
}: {
  settings: SystemSettingRead[];
  loaded: boolean;
  loadError: string;
  canEdit: boolean;
  onLoad: () => void;
  onSave: (key: string, value: string) => Promise<SystemSettingRead>;
}) {
  useEffect(() => {
    onLoad();
  }, [onLoad]);

  const dial = settings.find((s) => s.key === MIERA_AUTONOMIE_KEY);
  // Keep the dial out of the generic KV list so it never double-renders as a free-text row. (ICCINT-168: the
  // hand-entered model prices are gone — Náklady price with the list read from Claude Code.)
  const rest = settings.filter((s) => s.key !== MIERA_AUTONOMIE_KEY);

  // One tab, one load state. Each panel renders its own spinner/banner, so passing the shared
  // loading+error down to all three stacked the SAME red box three times over two hairlines —
  // reading as three separate failures instead of one. Render it once here and mount nothing else.
  if (loadError) {
    return (
      <div className="p-4 text-sm text-[var(--color-status-error)]">{loadError}</div>
    );
  }
  if (!loaded) {
    return (
      <div className="p-4 text-sm text-[var(--color-text-muted)]">Načítavam…</div>
    );
  }

  return (
    <div>
      <AutonomyDialPanel
        value={dial?.value ?? "plna"}
        isDefault={dial?.is_default ?? true}
        updatedByUsername={dial?.updated_by_username ?? null}
        updatedAt={dial?.updated_at ?? null}
        canEdit={canEdit}
        onSave={(level: MieraAutonomieLevel) =>
          onSave(MIERA_AUTONOMIE_KEY, level).then(() => undefined)
        }
        loading={false}
        loadError=""
      />
      <div className="border-t border-[var(--color-border-default)]" />
      <SystemSettingsPanel
        settings={rest}
        categories={SETTINGS_CATEGORIES}
        canEdit={canEdit}
        onSave={onSave}
        loading={false}
        loadError=""
      />
    </div>
  );
}

function AgentsTab({
  models,
  drafts,
  loadError,
  saveErrors,
  onLoad,
  onSave,
}: {
  models: { id: string; label: string }[];
  drafts: Record<string, AgentDraft>;
  loadError: string;
  saveErrors: Record<string, string>;
  onLoad: () => void;
  onSave: (roleId: string, draft: AgentDraft) => Promise<void>;
}) {
  useEffect(() => {
    onLoad();
  }, [onLoad]);
  return (
    <div>
      <AgentsPanel
        roles={AGENT_ROLES}
        models={models}
        efforts={AGENT_EFFORTS}
        helperModels={models}
        helperModelRoleIds={["ai_agent"]}
        drafts={drafts}
        onSave={onSave}
        loadError={loadError}
        saveErrors={saveErrors}
      />
      {/* CR-V2-038: honest clarity — "Max" is the ceiling (ultracode is NOT a higher level), and the
          AI Agent's dynamic-helper capability is built in, not a missing toggle. */}
      <div className="px-6 pb-6 space-y-1 text-[11px] text-[var(--color-text-muted)]">
        <p>
          <strong>„Max"</strong> je najvyššia úroveň uvažovania — niet vyššej. „Ultracode" nie je vyššia
          úroveň; je to len schopnosť spúšťať dynamických pomocníkov — a tú má Staviteľ zabudovanú.
        </p>
        <p>
          Model sa volí podľa <strong>rodiny</strong> — NEX Studio Visual vždy spustí jej najnovšiu verziu, takže nová
          verzia modelu nepotrebuje zmenu aplikácie. Pri voľbe je vidno, ktorá verzia naposledy naozaj bežala.
        </p>
        <p>
          Staviteľ si <strong>dynamických pomocníkov spúšťa sám</strong> pre paralelnú/hromadnú prácu
          (typicky Programovanie) — nie je to prepínač. „Model pomocníkov" určuje, na akom modeli bežia
          (predvolene lacný/rýchly; Opus len pre prioritný build). Auditor je nezávislý overovateľ a
          pomocníkov nespúšťa.
        </p>
      </div>
    </div>
  );
}

function UsersTab({
  users,
  loadError,
  canManage,
  onLoad,
  onCreate,
  onUpdate,
  onDelete,
  onChangePassword,
  onToggleActive,
}: {
  users: UserRead[];
  loadError: string | null;
  canManage: boolean;
  onLoad: () => void;
  onCreate: (data: UserFormData) => Promise<void>;
  onUpdate: (id: string, data: UserFormData) => Promise<void>;
  onDelete: (id: string) => Promise<void>;
  onChangePassword: (id: string, password: string) => Promise<void>;
  onToggleActive: (user: KitUserRead) => Promise<void>;
}) {
  useEffect(() => {
    onLoad();
  }, [onLoad]);
  return (
    <>
      {loadError && (
        <div className="mb-3 rounded-lg border border-[var(--color-state-error-bg)] bg-[var(--color-state-error-bg)] p-3 text-xs text-[var(--color-state-error-fg)]">
          {loadError} Zoznam nižšie preto nemusí byť úplný — nie je to isté ako „žiadni používatelia“.
        </div>
      )}
    <UsersPanel
      users={users}
      roleOptions={ROLE_OPTIONS}
      canManage={canManage}
      fieldSchema={USER_FIELD_SCHEMA}
      onCreate={onCreate}
      onUpdate={onUpdate}
      onDelete={onDelete}
      onChangePassword={onChangePassword}
      onToggleActive={onToggleActive}
      roleClass={roleCls}
    />
    </>
  );
}

function SessionsTab({
  sessions,
  loaded,
  loadError,
  canRevoke,
  resolveUsername,
  onLoad,
  onRevoke,
}: {
  sessions: UserSessionRead[];
  loaded: boolean;
  loadError: string;
  canRevoke: boolean;
  resolveUsername: (userId: string) => string;
  onLoad: () => void;
  onRevoke: (id: string) => Promise<void>;
}) {
  useEffect(() => {
    onLoad();
  }, [onLoad]);
  return (
    <SessionsPanel
      sessions={sessions}
      resolveUsername={resolveUsername}
      canRevoke={canRevoke}
      onRevoke={onRevoke}
      loading={!loaded}
      loadError={loadError}
    />
  );
}

// ─── SettingsPage ─────────────────────────────────────────────────────────────

export default function SettingsPage() {
  const user = useAuthStore((s) => s.user);
  const role = user?.role ?? "";
  const isRi = role === "ri";
  const isHaOrAbove = role === "ri" || role === "ha";
  // "Moje konto" (v4.0.50): self-profile save + own-password change need the auth store (re-login after a
  // password change, because it bumps token_version → the JWT is dead; refresh the store after a profile save).
  const login = useAuthStore((s) => s.login);
  const fetchMe = useAuthStore((s) => s.fetchMe);
  // DEV-643 — the colour theme, kept with the person's layout: the same choice as beside the light/dark switch.
  const theme = useUserLayoutStore((s) => s.layout?.theme ?? null);
  const saveLayout = useUserLayoutStore((s) => s.save);

  const handleSaveMyProfile = useCallback(
    async (data: { email: string; first_name: string; last_name: string; telegram_chat_id: string }) => {
      await updateMyProfileApi(data);
      await fetchMe(); // refresh the store so the sidebar display name / telegram reflect the save
    },
    [fetchMe],
  );

  const handleChangeMyPassword = useCallback(
    async (currentPassword: string, newPassword: string) => {
      if (!user) return;
      await changePasswordApi(user.id, newPassword, currentPassword);
      await login(user.username, newPassword); // token_version bumped → re-login for a live session
    },
    [user, login],
  );

  // ── System settings ──
  const [settings, setSettings] = useState<SystemSettingRead[]>([]);
  const [settingsLoaded, setSettingsLoaded] = useState(false);
  const [settingsLoadError, setSettingsLoadError] = useState("");

  const loadSettings = useCallback(() => {
    if (settingsLoaded) return;
    listSystemSettingsApi()
      .then((rows) => {
        setSettings(rows);
        setSettingsLoaded(true);
      })
      .catch(() => setSettingsLoadError("Nepodarilo sa načítať nastavenia."));
  }, [settingsLoaded]);

  const handleSaveSetting = useCallback(
    async (key: string, value: string): Promise<SystemSettingRead> => {
      // Returns the stored row so the panel can refresh its draft; we also
      // update the list so the override/timestamp metadata reflects the save.
      const updated = await updateSystemSettingApi(key, value);
      setSettings((prev) => prev.map((s) => (s.key === key ? updated : s)));
      return updated;
    },
    [],
  );

  // ── Agents (per-user model/effort, CR-NS-040) ──
  const [agentDrafts, setAgentDrafts] = useState<Record<string, AgentDraft>>({});
  const [agentModels, setAgentModels] = useState<{ id: string; label: string }[]>([]);
  const [agentsLoaded, setAgentsLoaded] = useState(false);
  const [agentsLoadError, setAgentsLoadError] = useState("");
  const [agentSaveErrors, setAgentSaveErrors] = useState<Record<string, string>>(
    {},
  );

  const loadAgents = useCallback(() => {
    if (agentsLoaded) return;
    Promise.all([listUserAgentSettingsApi(), listAgentModelsApi()])
      .then(([rows, models]) => {
        setAgentModels(models.map((m) => ({ id: m.id, label: modelOptionLabel(m) })));
        const initial: Record<string, AgentDraft> = {};
        for (const r of AGENT_ROLES) initial[r.id] = { model: "", effort: "", helperModel: "" };
        for (const row of rows) {
          initial[row.agent_role] = {
            model: row.model ?? "",
            effort: row.effort ?? "",
            helperModel: row.helper_model ?? "",
          };
        }
        setAgentDrafts(initial);
        setAgentsLoaded(true);
      })
      .catch(() =>
        setAgentsLoadError("Nepodarilo sa načítať konfiguráciu agentov."),
      );
  }, [agentsLoaded]);

  const handleSaveAgent = useCallback(
    async (roleId: string, draft: AgentDraft): Promise<void> => {
      setAgentSaveErrors((prev) => ({ ...prev, [roleId]: "" }));
      try {
        await upsertUserAgentSettingApi(roleId as PipelineAgentRole, {
          model: (draft.model || null) as AgentModel | null,
          effort: (draft.effort || null) as AgentEffort | null,
          // CR-V2-038: only the AI Agent shows the helper-model selector; other roles send null.
          helper_model: (draft.helperModel || null) as AgentModel | null,
        });
      } catch (e: unknown) {
        const msg = humanizeApiError(e, "Uloženie zlyhalo").message;
        setAgentSaveErrors((prev) => ({ ...prev, [roleId]: msg }));
        throw e; // rethrow so the panel does not flash a false success
      }
    },
    [],
  );

  // ── Users ──
  const [users, setUsers] = useState<UserRead[]>([]);
  const [usersLoaded, setUsersLoaded] = useState(false);
  // An empty table is a claim ("there are no users"), and the catch below used to make it for every
  // failure — an unreachable backend, an expired session, a 500. The sibling loaders on this very page
  // already report theirs; this one matched "the old page's silent failure" instead.
  const [usersLoadError, setUsersLoadError] = useState<string | null>(null);

  const loadUsers = useCallback(() => {
    if (usersLoaded) return;
    listUsersApi({ limit: 100 })
      .then((res) => {
        setUsers(res.items);
        setUsersLoaded(true);
        setUsersLoadError(null);
      })
      .catch(() => setUsersLoadError("Nepodarilo sa načítať používateľov."));
  }, [usersLoaded]);

  const handleCreateUser = useCallback(
    async (data: UserFormData): Promise<void> => {
      const u = await createUserApi({
        username: data.username,
        email: data.email,
        password: data.password,
        role: data.role as UserRole,
        first_name: data.first_name || null,
        last_name: data.last_name || null,
        telegram_chat_id: data.telegram_chat_id || null,
      });
      setUsers((prev) => [u, ...prev]);
    },
    [],
  );

  const handleUpdateUser = useCallback(
    async (id: string, data: UserFormData): Promise<void> => {
      const updated = await updateUserApi(id, {
        first_name: data.first_name || null,
        last_name: data.last_name || null,
        telegram_chat_id: data.telegram_chat_id || null,
        email: data.email,
        role: data.role as UserRole,
        is_active: data.is_active,
      });
      setUsers((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
    },
    [],
  );

  const handleChangePassword = useCallback(
    async (id: string, password: string): Promise<void> => {
      await changePasswordApi(id, password);
    },
    [],
  );

  const handleDeleteUser = useCallback(async (id: string): Promise<void> => {
    // Rejects (e.g. 409 FK conflict) propagate so the panel surfaces the
    // "deaktivovať" hint; the row is only dropped on success.
    await deleteUserApi(id);
    setUsers((prev) => prev.filter((x) => x.id !== id));
  }, []);

  const handleToggleActive = useCallback(
    async (u: KitUserRead): Promise<void> => {
      const updated = await updateUserApi(u.id, { is_active: !u.is_active });
      setUsers((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
    },
    [],
  );

  // ── Sessions (ha-or-above; live /user-sessions, CR-NS-079) ──
  const [sessions, setSessions] = useState<UserSessionListRow[]>([]);
  const [sessionsLoaded, setSessionsLoaded] = useState(false);
  const [sessionsLoadError, setSessionsLoadError] = useState("");

  const loadSessions = useCallback(() => {
    if (sessionsLoaded) return;
    listUserSessionsApi()
      .then((res) => {
        setSessions(res.items);
        setSessionsLoaded(true);
      })
      .catch(() => setSessionsLoadError("Nepodarilo sa načítať relácie."));
  }, [sessionsLoaded]);

  // The Sessions panel resolves user ids → names. The primary source is the session row itself (the list
  // endpoint returns the owner's username), because this tab is ha+ while the user directory below is
  // ri-only — a Medior used to see a column of bare UUIDs and had to judge a revoke blind. The directory
  // is still loaded when the caller may read it, as a fallback for rows whose owner name is missing.
  const loadSessionsTab = useCallback(() => {
    loadSessions();
    loadUsers();
  }, [loadSessions, loadUsers]);

  const handleRevokeSession = useCallback(
    async (id: string): Promise<void> => {
      await deleteUserSessionApi(id);
      setSessions((prev) => prev.filter((s) => s.id !== id));
    },
    [],
  );

  // Session rows first (every role on the tab gets those), user directory second (ri-only, empty for a
  // Medior) — see sessionUsernames.ts for why the column cannot rely on the directory alone.
  const usernameById = useMemo(() => buildUsernameIndex(sessions, users), [sessions, users]);

  const resolveUsername = useCallback(
    (uid: string) => usernameById[uid] ?? uid,
    [usernameById],
  );

  // ── Header badge (role coloring stays app-side; kit is role-agnostic) ──
  const headerRight = user ? (
    <span className="text-xs text-[var(--color-text-muted)]">
      Prihlásený ako{" "}
      <span className="text-[var(--color-role-name,var(--color-text-secondary))] font-medium">
        {user.username}
      </span>
      {" · "}
      <span className={`text-[11px] font-medium ${roleCls(role)}`}>{USER_ROLE_LABELS[role] ?? role}</span>
    </span>
  ) : undefined;

  return (
    <SettingsShell
      config={SETTINGS_KIT_CONFIG}
      currentUserRole={role}
      title="Nastavenia"
      headerRight={headerRight}
      panels={{
        system: (
          <SystemTab
            settings={settings}
            loaded={settingsLoaded}
            loadError={settingsLoadError}
            canEdit={isRi}
            onLoad={loadSettings}
            onSave={handleSaveSetting}
          />
        ),
        agents: (
          <AgentsTab
            models={agentModels}
            drafts={agentDrafts}
            loadError={agentsLoadError}
            saveErrors={agentSaveErrors}
            onLoad={loadAgents}
            onSave={handleSaveAgent}
          />
        ),
        konto: user ? (
          // "Moje konto" (v4.0.50): the self-scoped Users form — edit own name/e-mail/Telegram + change
          // own password. Username (login) + role (access) are read-only. Every role sees this tab.
          // DEV-320: below it the account's colour.
          <>
            <MyAccountPanel
              user={{
                username: user.username,
                role,
                email: user.email,
                first_name: user.first_name,
                last_name: user.last_name,
                telegram_chat_id: user.telegram_chat_id,
              }}
              roleLabel={USER_ROLE_LABELS[role] ?? role}
              onSaveProfile={handleSaveMyProfile}
              onChangePassword={handleChangeMyPassword}
              onTestTelegram={telegramTestApi}
              passwordMinLength={PASSWORD_MIN_LENGTH}
              theme={theme}
              onThemeChange={(next) => saveLayout({ theme: next })}
            />
            <SettingsExtraSections>
              <AccountColorPicker />
            </SettingsExtraSections>
          </>
        ) : null,
        users: (
          // canManage is unconditionally true: the old Users tab had no FE role
          // gate (the backend enforces authz), so to keep zero behaviour change
          // the management UI stays visible to every role.
          <>
            <UsersTab
              users={users}
              loadError={usersLoadError}
              canManage
              onLoad={loadUsers}
              onCreate={handleCreateUser}
              onUpdate={handleUpdateUser}
              onDelete={handleDeleteUser}
              onChangePassword={handleChangePassword}
              onToggleActive={handleToggleActive}
            />
            <SettingsExtraSections>
              {/* DEV-360: who answers for each account's tickets in Plane — read again when the accounts change. Each
                  panel's key names the panel (DEV-485): with no accounts yet both keys were empty, and React kept an
                  orphan copy of the first panel on the page. */}
              <PlaneResponsiblePanel
                key={`plane-responsible:${users
                  .map((u) => `${u.id}:${u.is_active}:${u.first_name}:${u.last_name}`)
                  .join("|")}`}
              />
              {/* DEV-483: which accounts decide the Staviteľ's questions with Poradca at once (the learners do not). */}
              <AgreementPanel key={`agreement:${users.map((u) => `${u.id}:${u.is_active}`).join("|")}`} />
              {/* DEV-769: which accounts only try UAT and record what they found. */}
              <UatTesterPanel key={`uat-tester:${users.map((u) => `${u.id}:${u.is_active}`).join("|")}`} />
            </SettingsExtraSections>
          </>
        ),
        sessions: (
          <SessionsTab
            sessions={sessions}
            loaded={sessionsLoaded}
            loadError={sessionsLoadError}
            canRevoke={isHaOrAbove}
            resolveUsername={resolveUsername}
            onLoad={loadSessionsTab}
            onRevoke={handleRevokeSession}
          />
        ),
      }}
    />
  );
}
