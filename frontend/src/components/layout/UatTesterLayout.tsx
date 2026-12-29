import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { AppShell, Brand, NavIcon, NavItem, Sidebar as ShellSidebar, UserCard } from "nex-shared";

import AccountBand from "./AccountBand";
import PageErrorBoundary from "@/components/layout/PageErrorBoundary";
import UatTesterPage from "@/pages/UatTesterPage";
import { useAuthStore } from "@/store/authStore";
import { useBackendVersion } from "@/hooks/useBackendVersion";
import { versionToPanel } from "@/lib/versionToPanel";
import { personName } from "@/utils/person";

/** DEV-769 — what the account card says a UAT tester is. @internal — exported for its test. */
export const TESTER_ROLE = "Prístup len do UAT";

/**
 * DEV-769 — the window of a „UAT tester“ account: the UAT tests and nothing else.
 *
 * 16.12.2026 the Director wants all of UAT tried by an account that tests, now Dedo and later an agent of the cockpit:
 * „Chcel by som však aby sme opravili kokpit tak, aby si mohol plnohodnotne otestovať celý UAT.“ Such an account may
 * not build, deploy or accept (the backend refuses it everywhere but the UAT tests), so its window offers none of it —
 * one page, whatever address it opens. The cockpit's own pages, strips and terminals are never drawn for it: each
 * would ask the backend for what it may not see.
 */
export default function UatTesterLayout() {
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(false);
  const backendVersion = useBackendVersion();
  const name = personName(user) || user?.username || "—";

  const sidebar = (
    <ShellSidebar
      collapsed={collapsed}
      onToggleCollapse={() => setCollapsed(!collapsed)}
      dense
      logo={
        <Brand
          initials="NSV"
          name="NEX Studio Visual"
          version={versionToPanel(backendVersion, import.meta.env.VITE_APP_VERSION)}
        />
      }
      footer={
        <UserCard
          initials={name.slice(0, 1).toUpperCase()}
          name={name}
          subtitle={TESTER_ROLE}
          onLogout={async () => {
            await logout();
            navigate("/login");
          }}
        />
      }
    >
      <NavItem icon={<NavIcon glyph="🧪" />} label="UAT" active onClick={() => navigate("/")} />
    </ShellSidebar>
  );

  return (
    <AppShell sidebar={sidebar}>
      <div data-testid="page-area" className="h-full overflow-y-auto">
        <PageErrorBoundary>
          <UatTesterPage />
        </PageErrorBoundary>
      </div>
      <AccountBand />
    </AppShell>
  );
}
