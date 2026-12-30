import { useLocation } from "react-router-dom";
import { Header, ThemePicker, ThemeToggle } from "nex-shared";
import { useUserLayoutStore } from "@/store/userLayoutStore";
import { useTheme } from "@/hooks/useTheme";
import { useAuthStore } from "@/store/authStore";
import { personName } from "@/utils/person";
import { purposeFor } from "@/lib/pagePurpose";
import SubscriptionUsageBar from "./SubscriptionUsageBar";
import SkusacQueueBar from "./SkusacQueueBar";

// Audit Theme 6: the breadcrumb names EVERY page (was only 4 → most read the generic "NEX Studio"). DEV-93: the
// router's own pages are checked against this list (test_Topbar_names_every_page), so a new page cannot fall out.
const breadcrumbMap: Record<string, string> = {
  "/": "Prehľad",
  "/getting-started": "Ako začať",
  "/projects": "Projekty",
  "/projects/new": "Nový projekt",
  "/sprievodca": "Sprievodca", // DEV-560
  "/projektant": "Projektant", // DEV-318, DEV-561 (was Nápady)
  "/notes": "Poznámky",
  "/riadiace-centrum": "Riadiace centrum",
  "/poradca": "Poradca",
  "/specifikacia": "Dokumenty",
  "/repozitar": "Repozitár",
  "/ns-code": "NS Code",
  "/zakaznici": "Zákazníci",
  "/instalacie": "Inštalácie",
  "/uat": "UAT",
  "/prod": "PROD",
  "/updates": "Aktualizácie",
  "/kb": "Dokumentácia",
  "/settings": "Nastavenia",
};

function breadcrumbFor(pathname: string): string {
  if (breadcrumbMap[pathname]) return breadcrumbMap[pathname];
  // Dynamic project-scoped paths (/projects/<slug>[/versions/<id>|/plane-tikety|/metrics]).
  if (pathname.startsWith("/projektant/")) return "Projektant"; // DEV-561 — one conversation with the Projektant
  if (pathname.startsWith("/projects/")) return "Projekt";
  return "NEX Studio Visual";
}

// Plain-Slovak explanation for the kept-abbreviation breadcrumbs (UAT/PROD), shown as a hover tooltip so a
// non-expert manager understands what the abbreviation means.
const breadcrumbTooltips: Record<string, string> = {
  "/uat": "Testovacie prostredie u zákazníka",
  "/prod": "Ostrá prevádzka",
};

export default function Topbar() {
  const location = useLocation();
  // E1 chrome unification (CR-NS-067): the theme toggle lives top-right in the header (the NEX Inbox vzor),
  // wired to the existing per-user ThemeContext.
  const { isDark, toggleDark } = useTheme();
  const theme = useUserLayoutStore((s) => s.layout?.theme ?? null);
  const saveLayout = useUserLayoutStore((s) => s.save);

  const user = useAuthStore((s) => s.user);
  const label = breadcrumbFor(location.pathname);
  const labelTooltip = breadcrumbTooltips[location.pathname];
  // DEV-562: what the page is for, in a sentence, beside its name — seen at a glance on every page.
  const purpose = purposeFor(location.pathname);

  // Audit Theme 6 (honesty): the old hardcoded green "Pripojené" dot was static markup — it never reflected
  // real connection state, so it lied when the backend/WS was down (the kernel-forbidden fake-green). Removed;
  // the Riadiace centrum shows the REAL connection state ("Spojenie stratené — obnovujem…") where it matters.
  return (
    <Header
      left={
        <div className="flex items-center gap-1.5 flex-1 min-w-0 overflow-hidden text-xs text-[var(--color-text-muted)]">
          <span className="text-[var(--color-text-muted)]">/</span>
          <span className="text-[var(--color-text-secondary)]" title={labelTooltip}>
            {label}
          </span>
          {/* Takes only the room the name leaves — on a phone the sentence is cut first, never the name. */}
          {purpose && (
            <span
              className="min-w-0 flex-1 truncate text-[var(--color-text-muted)]"
              data-testid="page-purpose"
              title={purpose}
            >
              — {purpose}
            </span>
          )}
        </div>
      }
      right={
        <div className="flex items-center gap-3">
          {/* DEV-1112: the runs of Tester UAT going and waiting — beside the limit, as the Director placed it; the limit
              stays right before the name (DEV-830). */}
          {user && <SkusacQueueBar />}
          {/* DEV-830: how much of the Claude subscription's limit is spent — before the name, as the Director placed it. */}
          {user && <SubscriptionUsageBar />}
          {/* DEV-320: whose window this is — the account's name beside its colour. */}
          {user && (
            <span
              data-testid="account-chip"
              className="flex items-center gap-1.5 text-xs text-[var(--color-text-secondary)]"
            >
              <span
                data-testid="account-chip-colour"
                className="h-2.5 w-2.5 rounded-full"
                style={{ backgroundColor: user.accent_color ?? "var(--color-text-muted)" }}
              />
              <span className="text-[var(--color-role-name,currentColor)]">{personName(user) || user.username}</span>
            </span>
          )}
          {/* DEV-643 — the colour theme beside the light/dark switch (the Director: „aby okrem v Nastaveniach bolo
              možné vybrať theme aj vedľa režimu hore - miesto tam je“); the same choice as in Moje konto. */}
          {/* On a phone the top bar has no room for it — the name of the page comes first; Moje konto has it too. */}
          <span className="hidden sm:inline-flex">
            <ThemePicker compact theme={theme} onChange={(next) => void saveLayout({ theme: next })} />
          </span>
          <ThemeToggle theme={isDark ? "dark" : "light"} onToggle={toggleDark} />
        </div>
      }
    />
  );
}
