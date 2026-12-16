import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import AccountLayout from "./components/layout/AccountLayout";
import { isUatTester } from "./services/permissions";
import ProtectedRoute from "./components/auth/ProtectedRoute";
import { ThemeProvider } from "./contexts/ThemeContext";
import { useEffect } from "react";
import { useAuthStore } from "./store/authStore";
import { scopeActiveContextTo } from "./store/activeContextStore";
import { useSessionKeepAlive } from "./hooks/useSessionKeepAlive";
import { useCockpitUpdatingWatch } from "./pwa/cockpitUpdating";
import { UpdateBanner } from "./pwa/UpdateBanner";
import { UpdatingBar } from "./pwa/UpdatingBar";
import { useVersionWatch } from "./pwa/useVersionWatch";
import { SETTINGS } from "./config/settings";

import LoginPage from "./pages/LoginPage";
import DashboardPage from "./pages/DashboardPage";
import GettingStartedPage from "./pages/GettingStartedPage";
import NotesPage from "./pages/NotesPage";
import ProjectsPage from "./pages/ProjectsPage";
import NewProjectPage from "./pages/NewProjectPage";
import ProjectDetailPage from "./pages/ProjectDetailPage";
import NewVersionPage from "./pages/NewVersionPage";
import VersionDetailPage from "./pages/VersionDetailPage";
import PlaneTicketsPage from "./pages/PlaneTicketsPage";
import MetricsPage from "./pages/MetricsPage";
import BillingPage from "./pages/BillingPage";
import KnowledgeBasePage from "./pages/KnowledgeBasePage";
import UpdatesPage from "./pages/UpdatesPage";
import ControlCenterPage from "./pages/ControlCenterPage";
import PoradcaPage from "./pages/PoradcaPage";
import IdeasPage from "./pages/IdeasPage";
import GuidePage from "./pages/GuidePage";
import ParamRedirect from "./components/common/ParamRedirect";
import SpecificationPage from "./pages/SpecificationPage";
import RepositoryPage from "./pages/RepositoryPage";
import NsCodePage from "./pages/NsCodePage";
import CustomersPage from "./pages/CustomersPage";
import InstallationsPage from "./pages/InstallationsPage";
import UatPage from "./pages/UatPage";
import ProdPage from "./pages/ProdPage";
import SettingsPage from "./pages/SettingsPage";

function App() {
  const username = useAuthStore((s) => s.user?.username);

  // The pinned project lives in localStorage PER USER (v4.0.90). Point the store
  // at this user's slot as soon as we know who they are — before that it reads the
  // anonymous slot, which is never written and so is always empty. Runs on logout
  // too (username → undefined), which parks the store back on the empty slot.
  useEffect(() => {
    scopeActiveContextTo(username);
  }, [username]);

  // Silently renew the session while the user is actively working so a
  // short-lived JWT never bounces them to /login mid-work (idle sessions still
  // expire — see the hook's security posture).
  // DEV-769: a UAT tester has no build to keep its session alive for.
  const tester = useAuthStore((s) => isUatTester(s.user));
  useSessionKeepAlive({ askAboutBuilds: !tester });

  // DEV-21: a window installed as an app stays open for days and the cockpit is deployed often — it must notice
  // a new version itself. The watch and its banner live ABOVE the router so the login screen gets them too.
  // DEV-63: every minute, not every fifteen — plus on switching to the window and on the server coming back.
  const { updateAvailable, applyUpdate, dismiss } = useVersionWatch({ intervalMs: SETTINGS.VERSION_CHECK_INTERVAL_MS });
  useCockpitUpdatingWatch(); // DEV-579: the update said in every window, and the new version offered right after it

  return (
    <ThemeProvider username={username}>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />

          <Route
            element={
              <ProtectedRoute>
                <AccountLayout />
              </ProtectedRoute>
            }
          >
            <Route index element={<DashboardPage />} />
            <Route path="getting-started" element={<GettingStartedPage />} />
            <Route path="notes" element={<NotesPage />} />
            {/* DEV-560: Sprievodca — a new project or a change of an existing one, then Projektant */}
            <Route path="sprievodca" element={<GuidePage />} />
            {/* DEV-318, DEV-561: Projektant (was Nápady) — a new project or a change designed with the Projektant */}
            <Route path="projektant" element={<IdeasPage />} />
            <Route path="projektant/:ideaId" element={<IdeasPage />} />
            {/* DEV-561: the old address of Nápady keeps working */}
            <Route path="napady" element={<Navigate to="/projektant" replace />} />
            <Route path="napady/:ideaId" element={<ParamRedirect to="/projektant/:ideaId" />} />
            <Route path="projects" element={<ProjectsPage />} />
            <Route path="projects/new" element={<NewProjectPage />} />
            <Route path="projects/:slug" element={<ProjectDetailPage />} />
            <Route path="projects/:slug/versions/new" element={<NewVersionPage />} />
            <Route path="projects/:slug/versions/:versionId" element={<VersionDetailPage />} />
            <Route path="projects/:slug/plane-tikety" element={<PlaneTicketsPage />} />
            <Route path="projects/:slug/metrics" element={<MetricsPage />} />
            <Route path="projects/:slug/billing" element={<BillingPage />} />
            <Route path="kb" element={<KnowledgeBasePage />} />
            {/* v2 (CR-V2-020): /project-specs (📖 Špecifikácie) removed — the
                page is retired. The single design doc now lives in Vývoj →
                Návrh (CR-V2-021); /kb remains for ICC-wide knowledge. The
                wildcard route below redirects any stale /project-specs link
                to the dashboard. */}
            {/* v2 spine STEP 1 (Chrbtica): the Riadiace centrum is ONE conversation-centred
                screen that replaces the old Vývoj build board + the AI Agent tab. The retired
                /vyvoj + /ai-agent routes redirect here so stale bookmarks
                survive; /cockpit + /coordinator keep their existing hop (→ /vyvoj / → /ai-agent,
                which redirect onward to /riadiace-centrum). Špecifikácia is the read-only spec
                shell (real .md wired in a later step). */}
            <Route path="riadiace-centrum" element={<ControlCenterPage />} />
            {/* ICCINT-167: Poradca — chats with a read-only agent; beside the build, above the pinned project */}
            <Route path="poradca" element={<PoradcaPage />} />
            <Route path="specifikacia" element={<SpecificationPage />} />
            <Route path="repozitar" element={<RepositoryPage />} />
            <Route path="ns-code" element={<NsCodePage />} />
            <Route path="ai-agent" element={<Navigate to="/riadiace-centrum" replace />} />
            <Route path="coordinator" element={<Navigate to="/ai-agent" replace />} />
            <Route path="vyvoj" element={<Navigate to="/riadiace-centrum" replace />} />
            <Route path="cockpit" element={<Navigate to="/vyvoj" replace />} />
            {/* v2: per-customer deploy nav surfaces (design §3 / §4.1).
                Zákazníci = CR-V2-025 (project-scoped registry).
                UAT / PROD = CR-V2-027 (version × customer matrix + Nasadiť + Akceptovať gate). */}
            <Route path="zakaznici" element={<CustomersPage />} />
            <Route path="instalacie" element={<InstallationsPage />} />
            <Route path="uat" element={<UatPage />} />
            <Route path="prod" element={<ProdPage />} />
            <Route path="updates" element={<UpdatesPage />} />
            <Route path="settings" element={<SettingsPage />} />
            {/* v4.0.50: "Moje konto" is now a tab inside Nastavenia — redirect the old standalone page. */}
            <Route path="account" element={<Navigate to="/settings" replace />} />
          </Route>

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
      {updateAvailable ? <UpdateBanner onApply={applyUpdate} onDismiss={dismiss} /> : <UpdatingBar />}
    </ThemeProvider>
  );
}

export default App;
