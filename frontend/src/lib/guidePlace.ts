// DEV-565 — where the bar of Sprievodca stands. Director 30.11.2026: „Riadok ohľadom nového projektu zostáva stale na
// obrazovke, nepozerajúc na to, že mám otvorený iný projekt“.
import type { Journey } from "@/services/api/journeys";

const GUIDE = "/sprievodca";
const DESIGNER = "/projektant";
const PROJECT_PAGES = "/projects/";

const inDesigner = (path: string): boolean => path === DESIGNER || path.startsWith(`${DESIGNER}/`);

/**
 * The screens the bar stands on: the Sprievodca; every screen while the journey's project is pinned; the Projektant
 * while the journey is at it; and the journey's own screen of a project (``/projects/<slug>…``, its project in the
 * address). Elsewhere — another project open — the journey waits as its tile in Rozpracované, one click away.
 */
export function standsHere(journey: Journey, pathname: string, pinned: string | null): boolean {
  const target = journey.target;
  if (pathname === GUIDE || !target) return true;
  if (target.project_slug && pinned === target.project_slug) return true;
  if (inDesigner(target.path)) return inDesigner(pathname);
  return pathname === target.path && pathname.startsWith(PROJECT_PAGES);
}
