import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { onServerChange } from "nex-shared";
import {
  CheckCircle2,
  ExternalLink,
  FolderOpen,
  Loader2,
  Lock,
  RefreshCw,
  RotateCcw,
  UploadCloud,
} from "lucide-react";

import {
  acceptCustomerUat,
  deployCustomer,
  getDeployMatrix,
  getDeployProgress,
  getUatChecks,
  type DeployProgress,
} from "@/services/api/deploy";
import AppTabLink from "@/components/common/AppTabLink";
import UatCards from "@/components/deploy/UatCards";
import DeployTimeChecks from "@/components/deploy/DeployTimeChecks";
import { openUatApp } from "@/lib/uatLaunch";
import { SETTINGS } from "@/config/settings";
import { ApiError } from "@/services/api";
import AdoptInstanceDialog from "@/components/deploy/AdoptInstanceDialog";
import InstallationDriftNotice from "@/components/deploy/InstallationDriftNotice";
import RebuildUatDialog from "@/components/deploy/RebuildUatDialog";
import UatSettingsDialog from "@/components/deploy/UatSettingsDialog";
import { humanizeApiError } from "@/services/apiError";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useAuthStore } from "@/store/authStore";
import { isUatTester } from "@/services/permissions";
import type { DeployEnvironment, DeployMatrix, DeployMatrixRow, DeployMissing, DeployResult } from "@/types/deploy";
import DeployMissingPanel from "@/components/deploy/DeployMissingPanel";
import DeployNotices from "@/components/deploy/DeployNotices";

/** DEV-584 — the note under a Nasadiť that waits for what the customer lacks (asked for under the row). */
const MISSING_NOTE = "najprv doplň, čo chýba — nižšie";
import { acceptanceTesting, combineProgress } from "@/lib/uatTesting";
import { DEPLOY_WAITS_FOR_UPDATE, useCockpitUpdatingStore } from "@/pwa/cockpitUpdating";

import DeployBlockNotice from "./DeployBlockNotice";
import { fmtDeployTime, fmtVer } from "./version";
import { DeployProgressPanel } from "./DeployProgressPanel";
import { fmtDuration } from "./duration";

/**
 * Shared version × customer matrix page for the UAT and PROD tabs (CR-V2-027,
 * design §3.3/§3.4/§3.5). One component drives both environments — the design's
 * "one code path, no internal/external branch" principle applied to the two
 * deploy surfaces, so the matrix, the Nasadiť dropdown, the empty/loading states
 * and the no-project guard never drift between them.
 *
 * Per-environment behaviour (`environment` prop):
 *   - **uat**  — per-customer link to the live UAT URL + an "Akceptovať" action
 *     that records who/when/version/customer and opens PROD for that pair (§3.5).
 *   - **prod** — Nasadiť is DISABLED until that (version, customer) UAT has been
 *     accepted (`accepted_versions`); the never-bypassed acceptance gate (§3.5,
 *     incident 2026-06-10). The backend enforces it too — the disabled control
 *     just stops a doomed submit.
 *
 * Different customers may run different versions simultaneously (§3.3): each row
 * carries its own currently-deployed version.
 *
 * Secret handling (CLAUDE.md §4/§5, OQ-5): nothing here reads or shows secret
 * material — secrets live only in the backend credentials store.
 */
export interface DeployMatrixPageProps {
  environment: DeployEnvironment;
}

// ``introPaused`` (v4.0.55): while nothing is deployable, the normal intro instructs a sequence the manager
// CANNOT start — and it sat directly above the notice explaining why. Telling someone to do the impossible
// is the same defect as the silent grey button, one line higher up.
/** DEV-769 — what the UAT tab says to a UAT tester instead of the deploy → test → accept the Manažér follows.
 *  DEV-929 — the tester deploys to UAT and changes the UAT settings too; the acceptance stays the Manažér's.
 *  @internal — exported for its test. */
export const TESTER_INTRO =
  "Skúšaš verziu u zákazníka v UAT: nasaď ju, otvor aplikáciu, prejdi skúšky a pri každej zapíš, či funguje. " +
  "Nastavenia pre UAT zmeníš cez „Nastavenia UAT…“ pri zákazníkovi. Prijatie verzie a PROD robí Manažér.";

/** DEV-929 — what a tester's row says once the UAT settings are stored. @internal — exported for its test. */
export const UAT_SETTINGS_SAVED = "Nastavenia UAT uložené — inštalácia ich dostane pri ďalšom nasadení.";

/** DEV-929 — what a tester's row says when the deploy waits for settings. @internal — exported for its test. */
export const TESTER_MISSING =
  "Doplň ich cez „Nastavenia UAT…“ pri zákazníkovi. Tajné kódy, inicializačné heslo a hodnoty pre PROD dopĺňa Manažér.";

const LABELS: Record<DeployEnvironment, { title: string; intro: string; introPaused: string; column: string }> =
  {
    uat: {
      title: "UAT",
      intro:
        "Per-zákazník testovacie nasadenie. Nasaď overenú verziu, otestuj ju na UAT URL a klikni Akceptovať — tým sa otvorí PROD pre danú verziu.",
      introPaused: "Per-zákazník testovacie nasadenie. Práve je pozastavené — dôvod aj ďalší krok sú nižšie.",
      column: "Verzia na UAT",
    },
    prod: {
      title: "PROD",
      intro:
        "Per-zákazník produkčné nasadenie. PROD je možné nasadiť až po akceptácii UAT danej verzie — bez akceptácie je Nasadiť zablokované.",
      introPaused: "Per-zákazník produkčné nasadenie. Práve je pozastavené — dôvod aj ďalší krok sú nižšie.",
      column: "Verzia v PROD",
    },
  };

// The one reason string for a role-blocked Akceptovať — used by the button tooltip and its visible note.
const ACCEPT_ROLE_REASON = "Akceptáciu (otvorenie PROD) môže vykonať iba Manažér.";
// The same treatment for the PROD "Nasadiť": the deploy route lets the project owner deploy to UAT but
// keeps PROD for the Manažér (ri), so on the PROD tab the button looked live to a Junior/Medior and then
// failed with 403 after the click. Disabled WITH a reason, exactly like Akceptovať.
const DEPLOY_PROD_ROLE_REASON = "Nasadenie do PROD môže vykonať iba Manažér.";

// v4.0.54: while a re-verification runs, the version leaves the finished state — so the matrix reads exactly
// like the blocked state for the WHOLE run (minutes). Poll quietly so the screen unblocks itself instead of
// leaving the manager to guess whether the click did anything.
const REVERIFY_POLL_INTERVAL_MS = 15000;
// DEV-493 — the whole report of the last deploy, in the sentences the backend wrote (what was built, the backup, what
// the check after the deploy read — NEX Knowledge, the address from outside —, what was cleaned up). The row showed the
// backup sentence alone, so the Manažér never saw that the reading of NEX Knowledge worked. The status word in front
// is dropped (the row says success by itself) and so is the part after „ | “ (the warnings, shown on their own).
function deployReport(detail: string | null): string | null {
  const report = (detail ?? "").split(" | ")[0]?.replace(/^(OK|FAIL|ERR)\b[:\s]*/, "").trim() ?? "";
  return report || null;
}

// DEV-493 — said beside the row when the deploy route refused because the deploy got blocked between the page's load
// and the click. It stays only while the block does: when the matrix says deployable again, it goes by itself.
const BLOCKED_MEANWHILE = "Nasadenie sa medzitým zablokovalo — dôvod je vysvetlený hore.";

// DEV-115 — how often a row asks whether a deploy runs on its installation: often while one runs (the step and the
// time are what tells work from a freeze), rarely otherwise (a deploy started from another window or by someone else).
/** DEV-649 — why the app is not opened from a row while its deploy runs. */
const CLOSED_WHILE_DEPLOYING = "Počas nasadenia sa aplikácia neotvára — počkaj, kým nasadenie skončí.";
const PROGRESS_POLL_RUNNING_MS = 2000;
const PROGRESS_POLL_IDLE_MS = 15000;
const RUNNING_REASON = "Na tejto inštalácii práve beží nasadenie — počkaj, kým skončí.";

export default function DeployMatrixPage({ environment }: DeployMatrixPageProps) {
  const navigate = useNavigate();
  const selectedProject = useActiveContextStore((s) => s.selectedProject);
  const slug = selectedProject?.slug;
  const labels = LABELS[environment];
  // DEV-769: a UAT tester tries the installation and records what it found — adopting and the acceptance are the
  // Manažér's, so the tester's screen does not offer them at all (the backend refuses them anyway).
  const tester = useAuthStore((s) => isUatTester(s.user));
  // DEV-929: on UAT the tester deploys too (Director 25.12.2026: „…v UAT si mal právo všetko robiť…“); PROD never.
  const operates = !tester || environment === "uat";
  // DEV-929: the customer whose UAT settings a tester is changing (null = the dialog is closed).
  const [uatSettingsOf, setUatSettingsOf] = useState<DeployMatrixRow | null>(null);

  // DEV-579: while NEX Studio Visual is being updated, no deploy starts — the restart would cut it in half.
  const cockpitUpdating = useCockpitUpdatingStore((s) => s.updating);
  const [loadedMatrix, setMatrix] = useState<DeployMatrix | null>(null);
  // DEV-1041 — a matrix answers for one project: while the next project's matrix loads, the one of the project left
  // behind is not loaded for this page — its customers, versions and rights are drawn and asked with nothing. 29.12.2026
  // NEX DualBook asked for its guide to NEX Inbox's version 2.5.0 and said „Návod na skúšku sa nepodarilo načítať —
  // Verzia 2.5.0 v projekte nie je.“
  const matrix = loadedMatrix?.project_slug === slug ? loadedMatrix : null;
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  // ICCINT-102: riadok, pre ktorý je otvorený dialóg prevzatia inštalácie (null = zavretý).
  const [adopting, setAdopting] = useState<DeployMatrixRow | null>(null);
  // DEV-238: the UAT row whose „Postaviť nanovo“ waits for the Manažér's consent in the dialog.
  const [rebuilding, setRebuilding] = useState<DeployMatrixRow | null>(null);
  // Per-customer chosen version in the Nasadiť dropdown (keyed by customer_id).
  const [picked, setPicked] = useState<Record<string, string>>({});
  // The customer_id currently mid-action (deploy/accept) → disables its row.
  const [busy, setBusy] = useState<string | null>(null);
  const [rowError, setRowError] = useState<Record<string, string>>({});
  // Audit Theme 4: the last DeployResult per customer (ok / url / bumped_to / warnings) — previously thrown
  // away, so the manager got no confirmation, no live link, no version-bump notice. It holds FAILED results
  // too (`ok: false` arrives as HTTP 200), and the render branches on `ok`.
  const [rowResult, setRowResult] = useState<Record<string, DeployResult>>({});
  // DEV-651 — a success said in the row (an adoption that deployed); errors stay in rowError.
  const [rowNotice, setRowNotice] = useState<Record<string, string>>({});
  // v4.0.30: the customer_id whose token-launch 'Spustiť' is mid-flight (minting + opening the app).
  const [launching, setLaunching] = useState<string | null>(null);

  // DEV-1041 — the project the page is pinned to now: an answer that comes late for a project left behind changes
  // nothing on the page (declared before the load below, so it is current when the load runs).
  const pinned = useRef(slug);
  useEffect(() => {
    pinned.current = slug;
  }, [slug]);

  /** ``quiet`` skips the loading state — used by the re-verify poll so the table doesn't flash. */
  const load = useCallback(
    (quiet = false) => {
      if (!slug) return;
      if (!quiet) setLoading(true);
      setLoadError(null);
      getDeployMatrix(slug)
        .then((next) => {
          if (slug !== pinned.current) return;
          setMatrix(next);
          // v4.0.54: drop picks that are no longer deployable. Without this a stale pick survived an
          // emptied list, so `pickedVersion` still returned a version and the DISABLED button carried the
          // POSITIVE tooltip "Nasadiť verziu X…" — the one explanation on screen asserting the opposite
          // of what the button did.
          setPicked((prev) => {
            const allowed = new Set(next.verified_versions);
            const kept = Object.fromEntries(Object.entries(prev).filter(([, v]) => allowed.has(v)));
            return Object.keys(kept).length === Object.keys(prev).length ? prev : kept;
          });
        })
        .catch((err) => {
          // A QUIET (background poll) failure must not blank the screen: the table already on screen is
          // still valid and the next tick retries. Only a load the user actually asked for reports an error,
          // because only that one leaves them looking at nothing.
          if (quiet || slug !== pinned.current) return;
          if (err instanceof ApiError) {
            setLoadError(humanizeApiError(err, "Načítanie zlyhalo").message);
          } else {
            setLoadError("Sieťová chyba pri načítavaní matice nasadení.");
          }
        })
        .finally(() => {
          if (!quiet && slug === pinned.current) setLoading(false);
        });
    },
    [slug],
  );

  useEffect(() => {
    load();
  }, [load]);

  // Self-refresh while a re-verification is in flight, so "Nasadiť" re-opens on its own when it goes green —
  // and, DEV-51, while the project's checks on the code to deploy are still running.
  const reverifyRunning =
    matrix?.deployability?.cause === "reverify_running" || matrix?.deployability?.cause === "ci_running";

  // DEV-493: a refusal that pointed at the block above is taken back when the block is gone — 23.11.2026 it kept
  // pointing at a reason no longer on the page, ten minutes after „Nasadiť“ was open again.
  const deployable = (matrix?.deployability?.cause ?? "ok") === "ok";
  useEffect(() => {
    if (!deployable) return;
    setRowError((prev) => {
      const kept = Object.fromEntries(Object.entries(prev).filter(([, msg]) => msg !== BLOCKED_MEANWHILE));
      return Object.keys(kept).length === Object.keys(prev).length ? prev : kept;
    });
  }, [deployable, matrix]);
  useEffect(() => {
    if (!reverifyRunning) return;
    const timer = window.setInterval(() => load(true), REVERIFY_POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [reverifyRunning, load]);
  // DEV-1113 — while a run of Tester UAT holds a deploy back, the page reads its customers again quietly, so the
  // greyed-out actions light up by themselves when the run ends or is stopped.
  const testerHolds = environment === "uat" && (matrix?.rows ?? []).some((row) => row.uat_tester_busy);
  useEffect(() => {
    if (!testerHolds) return;
    const timer = window.setInterval(() => load(true), SETTINGS.UAT_TESTER_BUSY_POLL_MS);
    return () => window.clearInterval(timer);
  }, [testerHolds, load]);
  // DEV-1130 — a card recorded anywhere on the screen changes whether „Akceptovať“ may go: the rows are read again
  // quietly, so the button lights up with the last green card (and greys again when a card is taken back).
  useEffect(() => {
    if (environment !== "uat") return;
    return onServerChange(({ path }) => {
      if (/^\/customers\/[^/]+\/uat-checks/.test(path)) load(true);
    });
  }, [environment, load]);

  // DEV-115 — which rows have a deploy running, asked from the SERVER (backend/services/deploy_progress.py). The
  // click's own `busy` lives only in this page: Director 14.10.2026 left for Zásobník mid-deploy and came back to the
  // old version, „Posledný pokus zlyhal“ and a live „Nasadiť“ — „Z toho mi nie je jasné či nasadenie sa prerušilo
  // alebo je to v poriadku.“ When a deploy ends, the matrix reloads so the row shows its result.
  const [running, setRunning] = useState<Record<string, DeployProgress>>({});
  const runningRef = useRef<Record<string, DeployProgress>>({});
  const rowIds = (matrix?.rows ?? []).map((r) => r.customer_id).join(",");
  // The page's own click asks often too — its row says the server's step within seconds, not after the idle pause.
  const askOften = Object.keys(running).length > 0 || busy !== null;
  useEffect(() => {
    if (!rowIds) return;
    let cancelled = false;
    const ids = rowIds.split(",");
    const tick = () => {
      void Promise.all(
        ids.map((id) =>
          getDeployProgress(id, environment).then(
            (p) => [id, p] as const,
            // Progress is an extra — a failed question keeps what the row showed, it never breaks the page.
            () => [id, runningRef.current[id] ?? null] as const,
          ),
        ),
      ).then((answers) => {
        if (cancelled) return;
        const next: Record<string, DeployProgress> = {};
        for (const [id, p] of answers) if (p?.bezi) next[id] = p;
        const ended = Object.keys(runningRef.current).some((id) => !(id in next));
        runningRef.current = next;
        setRunning(next);
        if (ended) load(true);
      });
    };
    tick();
    const timer = window.setInterval(tick, askOften ? PROGRESS_POLL_RUNNING_MS : PROGRESS_POLL_IDLE_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [rowIds, environment, askOften, load]);

  function setRowMsg(customerId: string, msg: string | null) {
    setRowError((prev) => {
      const next = { ...prev };
      if (msg === null) delete next[customerId];
      else next[customerId] = msg;
      return next;
    });
  }

  /** v4.0.30: token-launch 'Spustiť' — mint a short-lived UAT test launch token server-side and open the
   * deployed app LOGGED-IN (no NEX Manager round-trip). UAT + token-launch apps only. */
  async function handleLaunch(customerId: string) {
    if (!slug) return;
    setLaunching(customerId);
    setRowMsg(customerId, null);
    try {
      setRowMsg(customerId, await openUatApp(customerId, slug));
    } finally {
      setLaunching(null);
    }
  }

  /** DEV-649 — an open or launch control while a deploy runs: there, but not a link, and it says why. */
  function closedWhileDeploying(label: string) {
    return (
      <span
        aria-disabled="true"
        title={CLOSED_WHILE_DEPLOYING}
        className="mt-1 flex cursor-not-allowed items-center gap-1 text-[11px] text-[var(--color-text-muted)]"
      >
        <ExternalLink className="h-3 w-3" /> {label}
      </span>
    );
  }

  /** v4.0.30: the app-open control for a deployed cell. A token-launch app in UAT gets 'Spustiť'
   * (mint a short-lived test launch token → land logged-in); every other case keeps the plain
   * 'Otvoriť aplikáciu' link. Shared by the persistent cell link and the post-deploy result so an
   * operator never lands on a bare 'spusti z NEX Managera' page after a UAT deploy. */
  function renderLaunchOrOpen(customerId: string, url: string, deploying = false) {
    const launch = environment === "uat" && matrix?.auth_mode === "token";
    // DEV-649 — while a deploy runs the app is not opened from here: „nemal by podľa mňa byť aktívny link na spustenie
    // aplikácie "Otvoriť aplikáciu"“ (Director, 06.12.2026).
    if (deploying) return closedWhileDeploying(launch ? "Spustiť" : "Otvoriť aplikáciu");
    if (launch) {
      return (
        <button
          type="button"
          onClick={() => handleLaunch(customerId)}
          disabled={launching === customerId}
          className="mt-1 flex items-center gap-1 text-[11px] text-[var(--color-text-link)] hover:underline disabled:opacity-60"
          title="Spustí aplikáciu prihlásenú (UAT test launch)"
        >
          {launching === customerId ? (
            <Loader2 className="h-3 w-3 animate-spin" />
          ) : (
            <ExternalLink className="h-3 w-3" />
          )}
          Spustiť
        </button>
      );
    }
    // DEV-1135 — in the app's own tab, as every other opening of an app from the cockpit (DEV-702).
    return (
      <AppTabLink
        url={url}
        className="mt-1 flex items-center gap-1 text-[11px] text-[var(--color-text-link)] hover:underline pointer-coarse:min-h-6"
      >
        <ExternalLink className="h-3 w-3" /> Otvoriť aplikáciu
      </AppTabLink>
    );
  }

  /**
   * The version a row's Nasadiť will deploy: the explicit pick, else the newest verified — unless the customer runs
   * a newer one (DEV-416, 17.11.2026: NEX Manager offered and preselected 1.2.2 to customers on 1.6.0). Going back
   * to an older version is never a default; the Manažér picks it.
   */
  function pickedVersion(row: DeployMatrixRow): string | undefined {
    const explicit = picked[row.customer_id];
    if (explicit) return explicit;
    const newest = matrix?.verified_versions[0];
    return newest && olderThanRunning(row).includes(newest) ? undefined : newest;
  }

  /** DEV-420: the offered versions older code than what this installation runs — the backend's one rule. */
  function olderThanRunning(row: DeployMatrixRow): string[] {
    return (environment === "uat" ? row.uat_older_versions : row.prod_older_versions) ?? [];
  }

  /**
   * Why this row's Nasadiť cannot run — the full sentence for the tooltip plus the short line rendered
   * under the button. Three blocks, checked in the order the backend would reject them:
   *   1. role — PROD deploy is ri-only (UAT deploy is open to the project owner), so this one is
   *      per-environment, not per-page;
   *   2. nothing deployable — no verified version at all (the cause is explained above the table);
   *   3. the PROD acceptance gate (§3.5) — that (version, customer) has no recorded UAT acceptance.
   * Returns null when the deploy is allowed.
   */
  function gateBlock(row: DeployMatrixRow): { title: string; note: string } | null {
    // DEV-579: NEX Studio Visual is about to restart (or restarting) — a deploy started now would be cut in half.
    if (cockpitUpdating !== null) {
      return { title: DEPLOY_WAITS_FOR_UPDATE, note: "NEX Studio Visual sa aktualizuje" };
    }
    // The route's FIRST gate (owner-or-ri) applies to BOTH tabs, so it is checked before the
    // PROD-only one. Without it a Medior who does not own the project loaded the page — the matrix
    // read is laxer — and met a live-looking "Nasadiť" on UAT that 403s: the same defect one tab over.
    if (!canDeploy) {
      return {
        title: "Nasadzovať tento projekt môže jeho vlastník alebo Manažér.",
        note: "nemáš oprávnenie",
      };
    }
    if (environment === "prod" && !canDeployProd) {
      return { title: DEPLOY_PROD_ROLE_REASON, note: "nasadzuje Manažér" };
    }
    // DEV-1113 — a run of Tester UAT goes at this customer and the deploy would restart what it is trying (the app, its
    // NEX Manager, the NEX Knowledge it reads). The backend refuses the same with the same sentence.
    if (environment === "uat" && row.uat_tester_busy) {
      return { title: row.uat_tester_busy, note: row.uat_tester_busy };
    }
    const version = pickedVersion(row);
    if (!version && (matrix?.verified_versions.length ?? 0) > 0) {
      const running = fmtVer(environment === "uat" ? row.uat_version : row.prod_version);
      return {
        title:
          `U zákazníka beží verzia ${running}, novšia než tie, ktoré sa dajú nasadiť — návrat na staršiu verziu ` +
          "sa nepredvolí.",
        note: "beží novšia verzia",
      };
    }
    if (!version) return { title: "Žiadna overená verzia na nasadenie.", note: "pozastavené — dôvod hore" };
    if (environment === "prod" && !row.accepted_versions.includes(version)) {
      return {
        title: `PROD je zablokované: verzia ${fmtVer(version)} nemá akceptované UAT pre tohto zákazníka.`,
        note: "čaká na akceptáciu UAT",
      };
    }
    return null;
  }

  /** The gates of the row (above) and what the customer lacks — why this row's Nasadiť cannot run. */
  function deployBlock(row: DeployMatrixRow): { title: string; note: string } | null {
    const gate = gateBlock(row);
    if (gate) return gate;
    // DEV-584/585 — what the customer lacks is asked for under the row before the click, not refused after it.
    const missing = missingOf(row);
    if (missing) return { title: missing.said.join(" "), note: MISSING_NOTE };
    return null;
  }

  /** DEV-584/585 — what the customer lacks before a deploy in this tab's environment; ``null`` when nothing. */
  function missingOf(row: DeployMatrixRow): DeployMissing | null {
    const missing = environment === "uat" ? row.uat_missing : row.prod_missing;
    if (!missing) return null;
    return missing.settings.length > 0 || missing.admin_password || missing.apps.length > 0 ? missing : null;
  }

  /**
   * DEV-420 — the picked version is older than the one the installation runs: its database migrations do not know the
   * newer schema, and the app would not start. PROD never goes back; UAT only built anew („Postaviť nanovo“ — its data
   * go). The backend refuses the same (deploy.OLDER_ON_PROD / OLDER_ON_UAT); this says it before the click.
   */
  function olderBlock(row: DeployMatrixRow): { title: string; note: string } | null {
    const version = pickedVersion(row);
    const running = (environment === "uat" ? row.uat_version : row.prod_version) ?? "";
    if (!version || !olderThanRunning(row).includes(version)) return null;
    return environment === "prod"
      ? {
          title:
            `U zákazníka beží novšia verzia ${fmtVer(running)}. Staršia verzia ${fmtVer(version)} nepozná jej ` +
            "databázu a nenaštartovala by — návrat na staršiu verziu sa na PROD nerobí.",
          note: "beží novšia verzia",
        }
      : {
          title:
            `Na UAT beží novšia verzia ${fmtVer(running)}. Staršia verzia ${fmtVer(version)} nepozná jej databázu — ` +
            "nasadíš ju len cez „Postaviť nanovo“, ktoré údaje UAT zmaže.",
          note: "staršia verzia — len „Postaviť nanovo“",
        };
  }

  async function handleDeploy(row: DeployMatrixRow, fresh = false) {
    setRowNotice((prev) => ({ ...prev, [row.customer_id]: "" }));
    const version = pickedVersion(row);
    if (!version) return;
    setRowMsg(row.customer_id, null);
    setRowResult((prev) => {
      const next = { ...prev };
      delete next[row.customer_id];
      return next;
    });
    setBusy(row.customer_id);
    try {
      // DEV-238: „Postaviť nanovo“ — the backend takes the UAT installation down with its data first.
      const result = await deployCustomer(row.customer_id, {
        version_number: version,
        environment,
        ...(fresh ? { force_fresh: true } : {}),
      });
      setRowResult((prev) => ({ ...prev, [row.customer_id]: result }));
      load();
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409) {
          // The backend gate (never bypassed) rejected. TWO shapes reach this, and calling both "akceptačná
          // brána" was factually wrong on UAT, where no acceptance gate exists (v4.0.54): (a) the real PROD
          // acceptance gate; (b) a verification that went stale between page load and click — the matrix is
          // a snapshot and the page does not poll while a deploy is still possible. Never echo the raw
          // English backend text; reload so the notice above states the real, current cause in Slovak.
          const acceptanceGate = environment === "prod" && !row.accepted_versions.includes(version);
          setRowMsg(
            row.customer_id,
            acceptanceGate
              ? "Nasadenie zablokované (akceptačná brána)."
              : BLOCKED_MEANWHILE,
          );
          load();
        } else if (err.status === 403) {
          setRowMsg(row.customer_id, "Nasadenie je dostupné len pre rolu Manažér.");
        } else {
          // v4.0.58: the deploy gates (missing admin password, missing launch wiring) answer with a curated
          // plain-Slovak sentence that NAMES what to fix. Passing those through `humanizeApiError` replaced
          // them with "zadané údaje nie sú v poriadku" and buried the real one in a technical detail this
          // page never renders — the same silence this batch keeps removing, one layer down. Show a curated
          // backend sentence as-is (mirrors the 'Spustiť' handler above); anything else stays humanised.
          const curated =
            (err.status === 400 || err.status === 422) &&
            typeof err.message === "string" &&
            err.message &&
            err.message !== "[object Object]"
              ? err.message
              : null;
          setRowMsg(row.customer_id, curated ?? humanizeApiError(err, "Nasadenie zlyhalo").message);
        }
      } else {
        setRowMsg(row.customer_id, "Sieťová chyba pri nasadení.");
      }
    } finally {
      setBusy(null);
    }
  }

  async function handleAccept(row: DeployMatrixRow) {
    if (!row.uat_version) return;
    // DEV-91: the question says how much of the version was tried — the decision stays his. DEV-247: of every version
    // the UAT carries that the customer has not accepted, each change named with its version.
    const uatVersion = row.uat_version;
    const toTry = row.uat_versions_to_test?.length ? row.uat_versions_to_test : [uatVersion];
    const tested = await Promise.all(toTry.map((v) => getUatChecks(row.customer_id, v))).then(
      (all) => acceptanceTesting(combineProgress(all)),
      () => "",
    );
    if (
      !window.confirm(
        `Akceptovať UAT verziu ${fmtVer(row.uat_version)} pre zákazníka ${row.customer_name}? ` +
          tested +
          "Otvorí sa tým PROD nasadenie pre túto verziu.",
      )
    )
      return;
    setRowMsg(row.customer_id, null);
    setBusy(row.customer_id);
    try {
      await acceptCustomerUat(row.customer_id, { version_number: row.uat_version });
      load();
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 403) {
          setRowMsg(row.customer_id, "Akceptácia je dostupná len pre rolu Manažér.");
        } else {
          setRowMsg(row.customer_id, humanizeApiError(err, "Akceptácia zlyhala").message);
        }
      } else {
        setRowMsg(row.customer_id, "Sieťová chyba pri akceptácii.");
      }
    } finally {
      setBusy(null);
    }
  }

  // No project pinned — project-scoped page, mirror the Zákazníci empty state.
  if (!selectedProject) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 p-6 text-center">
        <FolderOpen className="h-10 w-10 text-[var(--color-text-muted)]" />
        <h2 className="text-sm font-semibold text-[var(--color-text-secondary)]">Nemáš vybraný projekt</h2>
        <p className="max-w-md text-xs text-[var(--color-text-muted)]">
          {labels.title} je viazané na projekt. Otvor <span className="font-mono">Projekty</span> a pripni projekt.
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

  const verified = matrix?.verified_versions ?? [];
  const rows = matrix?.rows ?? [];
  // v4.0.55: acceptance is the ri-only PROD gate (D3) — an owner-Junior saw "Akceptovať" enabled on their
  // OWN project and got a 403 on click. Disabled-with-a-reason, never a live-looking dead button.
  const canAccept = matrix?.can_accept ?? false;
  // v4.0.55 fixed the same defect for "Akceptovať" only. PROD deploy carries its own ri-only gate on the
  // route, so a Junior owner / a Medior got a live-looking "Nasadiť" on the PROD tab and a 403 on click.
  const canDeployProd = matrix?.can_deploy_prod ?? false;
  // The other half of the same story: the deploy route refuses a non-owner Medior on BOTH tabs.
  const canDeploy = matrix?.can_deploy ?? false;
  // The intro tells the manager to deploy → test → accept. While deployment is paused that is an instruction
  // they cannot follow, sitting directly above a notice saying so — so the paused state gets its own line.
  const deployPaused = (matrix?.deployability?.cause ?? "ok") !== "ok";
  const currentCol = environment === "uat" ? (r: DeployMatrixRow) => r.uat_version : (r: DeployMatrixRow) => r.prod_version;

  return (
    <div className="p-6">
      <div className="mb-1 flex items-center justify-between">
        <h1 className="text-base font-bold text-[var(--color-text-primary)]">{labels.title}</h1>
        <button
          onClick={() => load()}
          title="Obnoviť"
          className="flex items-center gap-1.5 rounded-lg border border-[var(--color-border-default)] px-3 py-1.5 text-xs text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Obnoviť
        </button>
      </div>
      <p className="mb-4 text-xs text-[var(--color-text-muted)]">
        Projekt <span className="text-[var(--color-text-secondary)]">{selectedProject.name}</span>.{" "}
        {tester ? TESTER_INTRO : deployPaused ? labels.introPaused : labels.intro}
      </p>

      {/* v4.0.54: WHY Nasadiť is closed + the way out, on BOTH tabs. Renders nothing when a version is
          deployable. Placed ABOVE the table so it can't be read as a per-row detail — one commit in the
          project un-verifies every unreleased finished version at once, so the cause is project-wide. */}
      {matrix && slug && operates && (
        <DeployBlockNotice
          block={matrix.deployability}
          projectSlug={slug}
          onReverifyStarted={() => load()}
        />
      )}

      {loading ? (
        <div className="flex items-center gap-2 py-12 text-sm text-[var(--color-text-muted)]">
          <Loader2 className="h-4 w-4 animate-spin" /> Načítavam…
        </div>
      ) : loadError ? (
        <div className="rounded-lg bg-[var(--color-state-error-bg)] px-3 py-2 text-sm text-[var(--color-state-error-fg)]">
          {loadError}
        </div>
      ) : rows.length === 0 ? (
        <div className="rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)] p-6 text-center text-sm text-[var(--color-text-muted)]">
          Zatiaľ žiadni zákazníci. Pridaj zákazníka v <span className="font-mono">Zákazníci</span>, potom sem nasadíš
          verziu.
        </div>
      ) : (
        <div className="overflow-hidden rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)]">
          {/* DEV-62: on a phone every customer is a card — the columns stack, each under its own label — so the
              version and the deploy and accept buttons are reached without sliding the table sideways. */}
          <table className="w-full text-left text-sm max-md:block">
            <thead className="max-md:hidden">
              <tr className="border-b border-[var(--color-border-default)] text-xs text-[var(--color-role-heading,var(--color-text-muted))]">
                <th className="px-3 py-2 font-medium text-[var(--color-role-heading,currentColor)]">Zákazník</th>
                <th className="px-3 py-2 font-medium text-[var(--color-role-heading,currentColor)]">{labels.column}</th>
                {operates && (
                  <>
                    <th className="px-3 py-2 font-medium text-[var(--color-role-heading,currentColor)]">Nasadiť verziu</th>
                    <th className="px-3 py-2 font-medium text-right text-[var(--color-role-heading,currentColor)]">Akcie</th>
                  </>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--color-border-default)] max-md:block">
              {rows.map((row) => {
                const progress = running[row.customer_id];
                const isBusy = busy === row.customer_id || progress !== undefined;
                const blocked = deployBlock(row);
                const adoptGate = gateBlock(row);
                const older = blocked ? null : olderBlock(row);
                const current = currentCol(row);
                const chosen = pickedVersion(row);
                // Env-generic live link (UAT or PROD), the last successful deploy result, and the UAT-accepted flag.
                const liveUrl = environment === "uat" ? row.uat_url : row.prod_url;
                // DEV-164: a Web project's installation has a link for every frontend (Administrácia, Web).
                const liveUrls = (environment === "uat" ? row.uat_urls : row.prod_urls) ?? [];
                // Audit #5: the newest attempt failed → flag it so the last-good/empty cell isn't read as green.
                const lastAttemptFailed =
                  environment === "uat" ? row.uat_last_attempt_failed : row.prod_last_attempt_failed;
                const result = rowResult[row.customer_id];
                // ICCINT-117 — čo o nasadení vie SERVER, nie prehliadač. Potvrdenie z kliku (`result`)
                // žije v pamäti a prvý F5 ho zmaže; toto prežije, lebo je to append-only audit.
                const lastDeployAt =
                  environment === "uat" ? row.uat_last_deploy_at : row.prod_last_deploy_at;
                const lastDeploySeconds =
                  environment === "uat" ? row.uat_last_deploy_seconds : row.prod_last_deploy_seconds;
                const lastDeployDetail =
                  environment === "uat" ? row.uat_last_deploy_detail : row.prod_last_deploy_detail;
                // DEV-645 — where the backup before the deploy lies is said in this report only (DEV-116 drew it as a
                // long line of its own too): „chcel by som, aby tento riadok bol presunutý do "Celé hládenia nasadenia"“.
                const lastDeployReport = deployReport(lastDeployDetail);
                // DEV-129: upozornenia úspešného nasadenia hovorí len tento riadok — zo servera, každé raz.
                // DEV-1068 — whether the customer's NEX Manager opens the app now comes first: an app deployed before its
                // NEX Manager stays unpaired until it is deployed again, and only this line says so.
                const lastDeployWarnings =
                  environment === "uat"
                    ? [...(row.uat_launch_pairing ? [row.uat_launch_pairing] : []), ...row.uat_last_deploy_warnings]
                    : row.prod_last_deploy_warnings;
                // DEV-992 — what that deploy said that is only information, drawn apart with ℹ.
                const lastDeployInformation =
                  environment === "uat" ? row.uat_last_deploy_information : row.prod_last_deploy_information;
                // Vybraná verzia je UŽ nasadená → nie je to ďalší krok, je to opakovanie. Neskrývame
                // ani nevypíname (prestavba po zásahu je legitímna) — len to pomenujeme, aby obrazovka
                // prestala vyzerať, že o nasadení nevie.
                const redeploy = !!chosen && !!current && chosen === current;
                const accepted =
                  environment === "uat" && !!row.uat_version && row.accepted_versions.includes(row.uat_version);
                // DEV-1130 — „Akceptovať“ only when every card to try in UAT is „Vyskúšané“; until then greyed with the
                // server's sentence, which the acceptance route refuses by too. The Director's goal: „Verzia bude
                // pripravená na PROD ak je všetko zelené.“
                const notGreen = !accepted && canAccept ? (row.acceptance_refusal ?? null) : null;
                return (
                  <tr key={row.customer_id} className="align-top max-md:block max-md:py-2">
                    {/* Customer */}
                    <td className="px-3 py-3 max-md:block max-md:py-1.5">
                      <div className="font-medium text-[var(--color-role-name,var(--color-text-primary))] md:min-w-[10rem]">{row.customer_name}</div>
                      <div className="font-mono text-[11px] text-[var(--color-role-code,var(--color-text-muted))]">{row.customer_slug}</div>
                      {environment === "prod" && row.prod_machine && (
                        <div className="text-[11px] text-[var(--color-text-muted)]">na stroji {row.prod_machine}</div>
                      )}
                      {/* DEV-929 — the tester's way to the values the UAT installation gets (the Manažér has Zákazníci). */}
                      {tester && environment === "uat" && slug && (
                        <button
                          type="button"
                          aria-haspopup="dialog"
                          onClick={() => setUatSettingsOf(row)}
                          className="mt-1 rounded-full border border-[var(--color-border-strong)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] transition-colors"
                        >
                          Nastavenia UAT…
                        </button>
                      )}
                    </td>

                    {/* Currently deployed version in this environment */}
                    <td className="px-3 py-3 max-md:block max-md:py-1.5">
                      <div className="mb-1 text-[11px] font-medium text-[var(--color-text-muted)] md:hidden">
                        {labels.column}
                      </div>
                      <div className="flex items-center gap-1.5">
                        {current ? (
                          <span className="rounded bg-[var(--color-surface)] px-1.5 py-0.5 font-mono text-xs text-[var(--color-role-version,var(--color-text-primary))]">
                            {fmtVer(current)}
                          </span>
                        ) : (
                          <span className="text-xs text-[var(--color-text-muted)]">—</span>
                        )}
                        {accepted && (
                          <span className="rounded-full border border-[var(--color-state-success-fg)]/40 bg-[var(--color-state-success-bg)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--color-state-success-fg)]">
                            Akceptované ✓
                          </span>
                        )}
                        {lastAttemptFailed && (
                          <span
                            title="Najnovší pokus o nasadenie zlyhal — beží stále predošlá verzia (alebo žiadna). Skús nasadiť znova."
                            className="rounded-full border border-[var(--color-state-error-fg)]/40 bg-[var(--color-state-error-bg)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--color-state-error-fg)]"
                          >
                            Posledný pokus zlyhal
                          </span>
                        )}
                        {/* ICCINT-102: keď nasadenie narazí na ručne písanú inštaláciu, cesta ďalej
                            musí byť TU, nie v termináli. Dialóg si sám zistí, či je vôbec čo preberať —
                            netipuje sa to z textu chybovej hlášky.

                            ⚠️ ICCINT-151: podmienka bola `lastAttemptFailed` — teda cesta sa otvorila až
                            po tom, čo si človek vyrobil červený záznam. 25.09.2026 to tak Director aj
                            zažil: „Nasadil som, zlyhalo — tlačidlo na prevzatie sa objavilo." Keby to
                            robil Tibor, musel by najprv pokaziť nasadenie, aby zistil, ako sa to robí
                            správne. Ručne písaná inštalácia je PRÁVE TÁ, o ktorej NEX Studio Visual nevie, čo v nej
                            beží — a to je `!current`. Na riadku, ktorý už spravuje, tlačidlo nie je:
                            tam niet čo preberať a bola by to pozvánka prepísať bežiacu inštaláciu. */}
                        {!tester && (lastAttemptFailed || !current) && (
                          <button
                            type="button"
                            aria-haspopup="dialog"
                            // DEV-650 — the gates of „Nasadiť“ hold for the adoption too (it deploys the picked version);
                            // what the customer lacks does not: the adoption may carry it over from the running one.
                            disabled={progress !== undefined || adoptGate !== null}
                            onClick={() => {
                              setRowNotice((prev) => ({ ...prev, [row.customer_id]: "" }));
                              setAdopting(row);
                            }}
                            className="rounded-full border border-[var(--color-border-strong)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] transition-colors disabled:opacity-40"
                            title={
                              progress
                                ? RUNNING_REASON
                                : adoptGate
                                  ? adoptGate.title
                                  : "Ak v cieľovom priečinku leží ručne písané nasadenie, tu ho prevezmeš pod správu NEX Studio Visual — s náhľadom, čo sa odloží. Netreba na to čakať, kým niečo zlyhá."
                            }
                          >
                            Prevziať inštaláciu…
                          </button>
                        )}
                      </div>
                      {/* ICCINT-117: KEDY sa to stalo — zo servera, takže to prežije refresh. Potvrdenie
                          z kliku („✓ Nasadené“) zostáva ako okamžitá odozva, ale už nie je JEDINÉ miesto,
                          kde sa dá zistiť, že nasadenie prebehlo. */}
                      {/* DEV-644 — a running deploy as a bar and its steps, with the estimate from the deploys before. */}
                      {progress && <DeployProgressPanel progress={progress} />}
                      {lastDeployAt && (
                        <div className="mt-1 text-[11px] text-[var(--color-text-muted)]">
                          nasadené <span className="text-[var(--color-role-time,currentColor)]">{fmtDeployTime(lastDeployAt)}</span>
                          {/* DEV-644 — „Presný dátum a čas nasadenia je uvedené, chcel by som aby bolo za tým vypísané
                              aj trvanie nasadenia. Chcem to aj pre UAT a aj pre PROD“. */}
                          {lastDeploySeconds != null && ` · trvalo ${fmtDuration(lastDeploySeconds)}`}
                        </div>
                      )}
                      {lastDeployReport && (
                        <details className="mt-0.5 text-[11px] text-[var(--color-text-muted)]">
                          <summary className="cursor-pointer select-none">Celé hlásenie nasadenia</summary>
                          <p className="mt-0.5 break-words">{lastDeployReport}</p>
                        </details>
                      )}
                      <DeployNotices
                        warnings={lastDeployWarnings}
                        information={lastDeployInformation}
                        className="mt-0.5 text-[11px]"
                      />
                      {/* DEV-955 — an installation raised before 5.52.0 may run the old shape of a service under the
                          new number; the card says how it differs from its version and offers to take the version's
                          settings. Not while a deploy runs, and not to a tester (it is a deploy of PROD too). */}
                      {!tester && current && !progress && (
                        <InstallationDriftNotice
                          customerId={row.customer_id}
                          customerName={row.customer_name}
                          environment={environment}
                          version={current}
                          lastDeployAt={lastDeployAt ?? null}
                          canTake={environment === "uat" ? canDeploy : canDeployProd}
                          closed={environment === "uat" ? (row.uat_tester_busy ?? null) : null}
                          onTaken={(taken) => {
                            setRowResult((prev) => ({ ...prev, [row.customer_id]: taken }));
                            load();
                          }}
                        />
                      )}
                      {liveUrl && liveUrls.length === 0 && renderLaunchOrOpen(row.customer_id, liveUrl, !!progress)}
                      {progress && liveUrls.map((link) => <div key={link.url}>{closedWhileDeploying(`Otvoriť: ${link.label}`)}</div>)}
                      {!progress && liveUrls.map((link) => (
                        <AppTabLink
                          key={link.url}
                          url={link.url}
                          className="mt-1 flex items-center gap-1 text-[11px] text-[var(--color-text-link)] hover:underline pointer-coarse:min-h-6"
                        >
                          <ExternalLink className="h-3 w-3" /> Otvoriť: {link.label}
                        </AppTabLink>
                      ))}
                    </td>

                    {operates && (
                    <>
                    {/* Nasadiť version picker (verified versions only) */}
                    <td className="px-3 py-3 max-md:block max-md:py-1.5">
                      <div className="mb-1 text-[11px] font-medium text-[var(--color-text-muted)] md:hidden">
                        Nasadiť verziu
                      </div>
                      {verified.length === 0 ? (
                        <span className="text-xs text-[var(--color-text-muted)]">
                          nič na nasadenie — dôvod hore
                        </span>
                      ) : (
                        <select
                          aria-label={`Verzia na nasadenie — ${row.customer_name}`}
                          value={chosen ?? ""}
                          disabled={isBusy}
                          onChange={(e) =>
                            setPicked((prev) => ({ ...prev, [row.customer_id]: e.target.value }))
                          }
                          className="rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1 font-mono text-xs text-[var(--color-text-primary)]"
                        >
                          {/* DEV-416: no default older than what the customer runs — the Manažér picks it himself. */}
                          {!chosen && (
                            <option value="" disabled>
                              vyber verziu
                            </option>
                          )}
                          {verified.map((v) => (
                            <option key={v} value={v}>
                              {fmtVer(v)}
                            </option>
                          ))}
                        </select>
                      )}
                      {/* DEV-115: the guess stands only until the server says the step and the time — then the
                          running line says it, and „~2 min“ would contradict its measured minutes. */}
                      {isBusy && !progress && (
                        <div className="mt-1 flex items-center gap-1 text-[11px] text-[var(--color-text-muted)]">
                          <Loader2 className="h-3 w-3 animate-spin" /> Nasadzujem… (~2 min, počkaj)
                        </div>
                      )}
                      {/* DEV-929 — a tester reads what is missing and fills the plain settings in its own dialog. */}
                      {slug && canDeploy && tester && missingOf(row) && (
                        <div className="mt-2 space-y-1 rounded-lg border border-[var(--color-state-warning-fg)]/40 bg-[var(--color-state-warning-bg)] p-2 text-[11px] text-[var(--color-state-warning-fg)]">
                          {(missingOf(row) as DeployMissing).said.map((sentence) => (
                            <p key={sentence}>{sentence}</p>
                          ))}
                          <p>{TESTER_MISSING}</p>
                        </div>
                      )}
                      {slug && canDeploy && !tester && missingOf(row) && (
                        <DeployMissingPanel
                          projectSlug={slug}
                          appName={selectedProject.name}
                          customerId={row.customer_id}
                          customerName={row.customer_name}
                          environment={environment}
                          missing={missingOf(row) as DeployMissing}
                          onProposalApplied={() => load(true)}
                          onSaved={async () => {
                            // „Uložiť a nasadiť“: when nothing but the settings held the deploy, it starts now — the
                            // backend checks everything again; otherwise the row is read anew and says what is left.
                            if (deployBlock(row)?.note === MISSING_NOTE && (missingOf(row)?.apps.length ?? 0) === 0) {
                              await handleDeploy(row);
                            } else {
                              load(true);
                            }
                          }}
                        />
                      )}
                      {rowError[row.customer_id] && (
                        <div className="mt-1 text-[11px] text-[var(--color-state-error-fg)]">
                          {rowError[row.customer_id]}
                        </div>
                      )}
                      {rowNotice[row.customer_id] && !isBusy && (
                        <div role="status" className="mt-1 text-[11px] text-[var(--color-state-success-fg)]">
                          ✓ {rowNotice[row.customer_id]}
                        </div>
                      )}
                      {/* A RUNTIME deploy failure answers HTTP 200 with `ok: false` (build failed, container
                          never came up, '/api' silent, migration failed, public route down, launch ticket not
                          mintable) — so the catch above never runs and this block painted the green "✓ Nasadené"
                          over a deploy that did not happen. Branch on `result.ok`; the reason is the backend's own
                          non-secret `event.detail` (schemas/deploy.py). */}
                      {result && !isBusy && (
                        <div
                          className={`mt-1 space-y-0.5 text-[11px] ${
                            result.ok
                              ? "text-[var(--color-state-success-fg)]"
                              : "text-[var(--color-state-error-fg)]"
                          }`}
                        >
                          {result.ok ? (
                            <div>✓ Nasadené{result.bumped_to ? ` — projekt povýšený na ${fmtVer(result.bumped_to)}` : ""}</div>
                          ) : (
                            <div>
                              ✗ Nasadenie zlyhalo{result.event.detail ? ` — ${result.event.detail}` : ""}
                            </div>
                          )}
                          {result.ok && result.url && renderLaunchOrOpen(row.customer_id, result.url)}
                          {/* DEV-129: a successful deploy's warnings are said by the row above, read back from the
                              server after the click — here they would be said twice. A failed deploy is not the
                              row's last good one, so its warnings are said only here. */}
                          {!result.ok && <DeployNotices warnings={result.warnings} information={result.information} />}
                        </div>
                      )}
                    </td>

                    {/* Actions: Nasadiť (+ Akceptovať on UAT) */}
                    <td className="px-3 py-3 max-md:block max-md:py-1.5">
                      <div className="flex flex-wrap items-center justify-end gap-2 max-md:justify-start">
                        {environment === "uat" && (
                          <button
                            onClick={() => handleAccept(row)}
                            // DEV-633: an accepted version is done — the badge says so, the button does not offer it again.
                            disabled={isBusy || !row.uat_version || !canAccept || accepted || notGreen !== null}
                            title={
                              progress
                                ? RUNNING_REASON
                                : !canAccept
                                ? ACCEPT_ROLE_REASON
                                : accepted && row.uat_version
                                  ? `Verzia ${fmtVer(row.uat_version)} je už akceptovaná`
                                  : notGreen
                                    ? notGreen
                                    : row.uat_version
                                      ? `Akceptovať UAT verziu ${fmtVer(row.uat_version)}`
                                      : "Najprv nasaď verziu na UAT"
                            }
                            className="flex items-center gap-1.5 rounded-lg border border-[var(--color-border-default)] px-2.5 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] disabled:opacity-40"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" /> Akceptovať
                          </button>
                        )}
                        {environment === "uat" && !canAccept && (
                          <span className="text-[11px] text-[var(--color-text-muted)]">
                            akceptáciu robí Manažér
                          </span>
                        )}
                        <button
                          onClick={() => handleDeploy(row)}
                          disabled={isBusy || verified.length === 0 || blocked !== null || older !== null}
                          title={
                            (progress ? RUNNING_REASON : null) ??
                            blocked?.title ??
                            older?.title ??
                            (redeploy
                              ? `Verzia ${fmtVer(chosen)} už na ${labels.title} beží — toto ju postaví a nasadí znova.`
                              : `Nasadiť verziu ${fmtVer(chosen)} do ${labels.title}`)
                          }
                          /* ICCINT-117: opakované nasadenie stráca plnú farbu. Neskrýva sa ani nevypína —
                             prestavba po zásahu je legitímna — len prestane vyzerať ako ďalší krok. */
                          className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium disabled:opacity-40 ${
                            redeploy
                              ? "border border-[var(--color-border-default)] text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]"
                              : "bg-primary-600 text-white hover:bg-primary-500"
                          }`}
                        >
                          {isBusy ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (blocked || older) && environment === "prod" ? (
                            <Lock className="h-3.5 w-3.5" />
                          ) : (
                            <UploadCloud className="h-3.5 w-3.5" />
                          )}
                          {redeploy ? "Nasadiť znova" : "Nasadiť"}
                        </button>
                        {/* DEV-238: a UAT installation an earlier deploy left broken can be built again from scratch —
                            only where one exists, and only after the consent in RebuildUatDialog. Never on PROD. */}
                        {environment === "uat" && row.uat_version && verified.length > 0 && (
                          <button
                            onClick={() => setRebuilding(row)}
                            disabled={isBusy || blocked !== null}
                            title={
                              (progress ? RUNNING_REASON : null) ??
                              blocked?.title ??
                              `Zruší inštaláciu UAT aj s jej dátami a postaví ju nanovo z verzie ${fmtVer(chosen)}.`
                            }
                            className="flex items-center gap-1.5 rounded-lg border border-[var(--color-border-default)] px-2.5 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] disabled:opacity-40"
                          >
                            <RotateCcw className="h-3.5 w-3.5" /> Postaviť nanovo
                          </button>
                        )}
                      </div>
                      {environment === "uat" && notGreen && (
                        <div className="mt-1 text-right text-[11px] text-[var(--color-text-muted)]">{notGreen}</div>
                      )}
                      {/* v4.0.54: this line used to be PROD-only and hardcoded to the acceptance gate — so on
                          UAT (the incident tab) a disabled button got no visible line at all, and on PROD it
                          asserted a cause that was often not the real one. Now both tabs get a line, and it
                          names which of the three blocks (role / nothing deployable / acceptance) is in force. */}
                      {(blocked ?? older) && (
                        <div className="mt-1 text-right text-[11px] text-[var(--color-text-muted)]">
                          {(blocked ?? older)?.note}
                        </div>
                      )}
                    </td>
                    </>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* DEV-982: the cards of the version's UAT test under the table — where each stands, opened to its description and
          result, recorded right there; Tester UAT (DEV-980) is run from the top of them. */}
      {environment === "uat" && slug && (
        <UatCards
          slug={slug}
          rows={rows}
          onAccept={(row) => void handleAccept(row)}
          onProd={() => navigate("/prod")}
          byTicket={matrix?.auth_mode === "token"}
          appName={selectedProject.name}
          tester={tester}
        />
      )}
      {/* DEV-727: on PROD, the changes tried at the deployment of the versions it brings each customer. */}
      {environment === "prod" && slug && <DeployTimeChecks slug={slug} rows={rows} verified={verified} />}

      {/* DEV-929: a tester changes what the customer's UAT installation gets of the settings. */}
      {uatSettingsOf && slug && (
        <UatSettingsDialog
          projectSlug={slug}
          appName={selectedProject.name}
          customerId={uatSettingsOf.customer_id}
          customerName={uatSettingsOf.customer_name}
          onClose={() => setUatSettingsOf(null)}
          onSaved={() => {
            const id = uatSettingsOf.customer_id;
            setUatSettingsOf(null);
            setRowNotice((prev) => ({ ...prev, [id]: UAT_SETTINGS_SAVED }));
            void load(true);
          }}
        />
      )}

      {/* DEV-238: „Postaviť nanovo“ on UAT — only after the explicit consent in the dialog. */}
      {rebuilding && (
        <RebuildUatDialog
          customerName={rebuilding.customer_name}
          versionLabel={fmtVer(pickedVersion(rebuilding) ?? "")}
          onCancel={() => setRebuilding(null)}
          onConfirm={() => {
            const row = rebuilding;
            setRebuilding(null);
            void handleDeploy(row, true);
          }}
        />
      )}

      {/* ICCINT-102: prevzatie ručne písanej inštalácie — samostatné rozhodnutie s náhľadom
          a odpísaným potvrdením. NIE je to prepínač pri „Nasadiť“. */}
      {adopting && (
        <AdoptInstanceDialog
          customerId={adopting.customer_id}
          customerName={adopting.customer_name}
          environment={environment}
          versionNumber={pickedVersion(adopting) ?? ""}
          onClose={() => setAdopting(null)}
          onAdopted={(sprava, ok) => {
            const id = adopting.customer_id;
            setRowNotice((prev) => ({ ...prev, [id]: ok ? sprava : "" }));
            setRowMsg(id, ok ? null : sprava);
            void load();
          }}
        />
      )}
    </div>
  );
}
