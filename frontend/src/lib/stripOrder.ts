/**
 * DEV-1090 — moving a project's tab in the strip „Rozpracované“: by dragging it onto another tab (before or after it)
 * or by Ctrl+Shift+arrow on the tab picked by Tab. The order is kept for the account on the server.
 */
import type { StripTab } from "@/services/api/standing";

/** Where a dragged tab falls: before or after the tab under the pointer. */
export interface DropAt {
  projectId: string;
  after: boolean;
}

/** The keys that move the tab in focus one place left or right — said to a screen reader on every tab. */
export const MOVE_HINT = "Poradie zmeníš ťahaním myšou alebo klávesmi Ctrl+Shift+šípka doľava či doprava.";

/** The strip with *projectId*'s tab put before or after the tab it fell on; the same strip when it fell on itself. */
export function movedTo(tabs: StripTab[], projectId: string, at: DropAt): StripTab[] {
  const moving = tabs.find((tab) => tab.project_id === projectId);
  if (!moving) return tabs;
  const rest = tabs.filter((tab) => tab.project_id !== projectId);
  const target = rest.findIndex((tab) => tab.project_id === at.projectId);
  // Fallen on itself (not among the rest) or on a tab gone meanwhile — nothing moves.
  if (target < 0) return tabs;
  const index = at.after ? target + 1 : target;
  return [...rest.slice(0, index), moving, ...rest.slice(index)];
}

/** The strip with *projectId*'s tab one place left (-1) or right (+1); ``null`` at the strip's edge. */
export function movedBy(tabs: StripTab[], projectId: string, step: -1 | 1): StripTab[] | null {
  const from = tabs.findIndex((tab) => tab.project_id === projectId);
  const to = from + step;
  if (from < 0 || to < 0 || to >= tabs.length) return null;
  const order = [...tabs];
  [order[from], order[to]] = [order[to] as StripTab, order[from] as StripTab];
  return order;
}

/** What a screen reader says after a move. */
export function movedSaid(tabs: StripTab[], projectId: string): string {
  const index = tabs.findIndex((tab) => tab.project_id === projectId);
  const tab = tabs[index];
  return tab ? `${tab.project_name} je teraz na ${index + 1}. mieste z ${tabs.length}.` : "";
}
