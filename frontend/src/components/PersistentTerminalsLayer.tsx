/**
 * PersistentTerminalsLayer — mounts the persistent **break-glass** claude CLI
 * ``<AgentTerminal/>`` (raw xterm PTY) ABOVE the app content
 * so its WebSocket + xterm.js stay alive when React Router navigates to/from
 * ``/ai-agent`` (CR-NS-004; narrowed to the single terminal in CR-NS-039;
 * route + slot re-keyed ``/coordinator``→``/ai-agent`` / ``coordinator``→
 * ``ai-agent`` in CR-V2-022, OQ-7).
 *
 * v2.0.0 (CR-V2-015/022): the AI Agent tab's PRIMARY surface is the
 * event-rendered transcript + relay rendered by the page itself — NOT this raw
 * byte stream. This layer keeps the raw xterm alive only for the break-glass
 * debug PTY, mounted at z-0 beneath the page and revealed when the page asks for
 * it; the page header chrome + transcript sit on top.
 *
 * Visibility is a pure CSS switch — the active route's slot is
 * ``display: block``; an inactive slot is ``display: none`` (still in the
 * DOM, WS still pumping, scrollback preserved).
 *
 * Lifecycle:
 *
 *   * Mount → if Director and store not yet ``initialized`` → ``refresh()``
 *   * Auth change to ``null`` → ``reset()`` (terminals unmount cleanly)
 *   * Lazy spawn — the visited set tracks roles the user has actually
 *     navigated to; a slot whose session exists in the backend but the
 *     user has not opened yet stays unmounted (no idle WS).
 *
 * Layout — the layer is mounted as a sibling of ``<Outlet/>`` inside
 * :file:`components/layout/AppLayout.tsx`'s ``<main>`` which is set to
 * ``relative``. Each slot is ``absolute inset-0 z-0`` and was overlaid by
 * the retired AI Agent tab's opaque header chrome
 * (``relative z-10`` + ``bg-[var(--color-surface)]``) so the page header stayed visible
 * on top of the terminal viewport without any offset math or portals.
 */

import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

import { AgentTerminal } from "@/components/AgentTerminal";
import { TOKEN_STORAGE_KEY } from "@/services/api";
import type { AgentRole } from "@/services/api/agentTerminal";
import {
  useAgentTerminalStore,
  type SlotState,
} from "@/store/agentTerminalStore";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useAuthStore } from "@/store/authStore";
import { isAdminAccount } from "@/services/permissions";

function matchActiveRole(): AgentRole | null {
  // v2 spine STEP 1 (Chrbtica): the /ai-agent route retired to a redirect onto /riadiace-centrum (App.tsx),
  // so the break-glass PTY no longer has a live route to reveal it. matchActiveRole now matches NOTHING — the
  // terminal layer + store stay mounted (proven debug plumbing intact) but dormant. A future break-glass
  // entry point can re-key this without resurrecting the retired AI Agent tab.
  return null;
}

export function PersistentTerminalsLayer() {
  const location = useLocation();
  const user = useAuthStore((s) => s.user);

  const aiAgent = useAgentTerminalStore((s) => s["ai-agent"]);
  const initialized = useAgentTerminalStore((s) => s.initialized);
  const breakGlassOpen = useAgentTerminalStore((s) => s.breakGlassOpen);
  const refresh = useAgentTerminalStore((s) => s.refresh);
  const reset = useAgentTerminalStore((s) => s.reset);

  // Agent terminals attach to PROJECTS, so this is the project world: the admin account, not the
  // ri role. A project owner reaches his own agents through the project screens.
  const isDirector = isAdminAccount(user);

  // Init + teardown driven by auth. The store rebuilds itself from the
  // backend after every login; ``reset()`` clears it on logout so a
  // subsequent login starts fresh.
  useEffect(() => {
    if (isDirector && !initialized) void refresh();
    if (!user) reset();
  }, [isDirector, user, initialized, refresh, reset]);

  // DEV-537: one console per build — when this window switches to another build, it shows that build's console.
  const pinnedSlug = useActiveContextStore((s) => s.selectedProject?.slug);
  useEffect(() => {
    if (isDirector && initialized) void refresh();
    // `initialized` and `refresh` must not re-run this — only a switch of the window's build does.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pinnedSlug]);

  // Lazy spawn — slot's WS only attaches after the first time the user
  // has actually navigated to that role's route. A session sitting in
  // the BE for an unvisited role stays detached.
  const [visited, setVisited] = useState<Set<AgentRole>>(new Set());
  useEffect(() => {
    const role = matchActiveRole();
    if (role && !visited.has(role)) {
      setVisited(new Set([...visited, role]));
    }
  }, [location.pathname, visited]);

  const token =
    typeof window !== "undefined"
      ? window.localStorage.getItem(TOKEN_STORAGE_KEY)
      : null;

  if (!isDirector || !token) return null;

  const activeRole = matchActiveRole();
  const entries: Array<[AgentRole, SlotState]> = [["ai-agent", aiAgent]];

  return (
    <>
      {entries.map(([role, slot]) => {
        if (!slot.session) return null;
        if (!visited.has(role)) return null;
        // v2 (CR-V2-022): the raw xterm reveals only on the AI Agent route AND when the Manažér opted into
        // the break-glass console; otherwise it stays mounted (WS pumping, scrollback alive) but hidden
        // behind the page's event-rendered transcript.
        const visible = activeRole === role && breakGlassOpen;
        return (
          <div
            key={role}
            className="absolute inset-0"
            style={{ display: visible ? "block" : "none", zIndex: 0 }}
          >
            <AgentTerminal
              key={slot.session.id}
              sessionId={slot.session.id}
              token={token}
              onEnded={() => void refresh()}
            />
          </div>
        );
      })}
    </>
  );
}
