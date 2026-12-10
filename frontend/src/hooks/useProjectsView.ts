// DEV-716, DEV-717 — what the person chose on Projekty (the board or the list, the filters, the folded columns, the
// list's order), remembered in this browser. Only a convenience: a browser that keeps nothing shows the defaults.
import { useEffect, useState } from "react";
import { NO_FILTERS, type Filters, type SortKey } from "@/lib/projectBoard";
import type { BoardColumn } from "@/services/api/projectBoard";

export interface ProjectsView {
  mode: "board" | "list";
  filters: Filters;
  folded: BoardColumn[];
  sort: { key: SortKey; ascending: boolean };
}

const KEY = "nsv-projects-view";
const DEFAULT_VIEW: ProjectsView = {
  mode: "board",
  filters: NO_FILTERS,
  folded: ["archived"],
  sort: { key: "name", ascending: true },
};

function read(): ProjectsView {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "null") as Partial<ProjectsView> | null;
    if (!saved) return DEFAULT_VIEW;
    return {
      mode: saved.mode === "list" ? "list" : "board",
      filters: { ...NO_FILTERS, ...(saved.filters ?? {}) },
      folded: Array.isArray(saved.folded) ? saved.folded : DEFAULT_VIEW.folded,
      sort: saved.sort ?? DEFAULT_VIEW.sort,
    };
  } catch {
    return DEFAULT_VIEW;
  }
}

export function useProjectsView(): [ProjectsView, (change: Partial<ProjectsView>) => void] {
  const [view, setView] = useState<ProjectsView>(read);
  useEffect(() => {
    try {
      localStorage.setItem(KEY, JSON.stringify(view));
    } catch {
      // Nothing kept — the page still works, with the defaults next time.
    }
  }, [view]);
  return [view, (change) => setView((v) => ({ ...v, ...change }))];
}
