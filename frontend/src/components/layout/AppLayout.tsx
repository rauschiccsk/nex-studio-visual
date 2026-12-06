import { useEffect } from "react";
import { Outlet } from "react-router-dom";
import { AppShell } from "nex-shared";
import Sidebar from "./Sidebar";
import Topbar from "./Topbar";
import AccountBand from "./AccountBand";
import OpenVersionsStrip from "./OpenVersionsStrip";
import GuideBar from "@/components/journey/GuideBar";
import PageErrorBoundary from "@/components/layout/PageErrorBoundary";
import { PersistentTerminalsLayer } from "@/components/PersistentTerminalsLayer";
import { useAuthStore } from "@/store/authStore";
import { useUserLayoutStore } from "@/store/userLayoutStore";
import { usePersonTheme } from "@/hooks/usePersonTheme";

export default function AppLayout() {
  // DEV-82: the person's own layout (panel widths, collapsed sidebar) — read once per signed-in person.
  const userId = useAuthStore((s) => s.user?.id);
  const loadLayout = useUserLayoutStore((s) => s.load);
  useEffect(() => {
    if (userId) void loadLayout();
  }, [userId, loadLayout]);
  // DEV-643 — the person's colour theme on top of light and dark, kept with their layout.
  usePersonTheme();

  return (
    <AppShell sidebar={<Sidebar />} header={<Topbar />}>
      {/* DEV-566: the strips take their height and the page the rest — a page as tall as the window (Riadiace
          centrum, Projektant) keeps its composer on the screen, and a long page scrolls inside its own area. The
          shell's <main> scrolled as a whole, so the strips pushed the bottom of a full-height page out of the window. */}
      <div className="flex h-full flex-col">
        {/* DEV-537: every open version above every screen — one click switches this window to that build. */}
        <OpenVersionsStrip />
        {/* DEV-538: the journey this window follows — the whole way, what to do now, „Pokračovať“. */}
        <GuideBar />
        <div data-testid="page-area" className="relative min-h-0 flex-1 overflow-y-auto">
          {/* DEV-192: a page that crashes says so here — the menu and the top bar stay. */}
          <PageErrorBoundary>
            <Outlet />
          </PageErrorBoundary>
        </div>
      </div>
      {/* Overlay anchored in AppShell's relative <main> region. */}
      <PersistentTerminalsLayer />
      {/* DEV-320: the account's colour across the top and its name in the window's title. */}
      <AccountBand />
    </AppShell>
  );
}
