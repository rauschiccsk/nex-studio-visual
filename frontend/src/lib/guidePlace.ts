// DEV-565 — where the bar of Sprievodca stands. Director 30.11.2026: „Riadok ohľadom nového projektu zostáva stale na
// obrazovke, nepozerajúc na to, že mám otvorený iný projekt“.
import type { Journey } from "@/services/api/journeys";

const GUIDE = "/sprievodca";
const CONTROL_CENTER = "/riadiace-centrum";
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

/**
 * DEV-599 — the bar of Sprievodca stands on Riadiace centrum and leads the version open there: the phases it shows are
 * this version's, so the page does not draw them a second time. Director 02.12.2026: „…nemá zmyseľ zobraziť ak je
 * zobrazený riadok Sprievodcu. Zbytočne zdovená informácia, ktorý berie priestor.“
 */
export function guidesVersion(journey: Journey | null, versionId: string | null, pinned: string | null): boolean {
  return !!journey && !!versionId && journey.version_id === versionId && standsHere(journey, CONTROL_CENTER, pinned);
}
