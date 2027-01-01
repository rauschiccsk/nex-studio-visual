// DEV-1331 — after Tester UAT every card that did not pass is in its group with its one step (the backend's
// uat_next_step); the UAT page finds a card's group by its version and title, and the step „Založiť novú verziu“ opens
// the New Version screen of DEV-1329 with the tickets of every card a new version fixes already marked — one new
// version for all of them. The person always clicks; the page never decides for them.
import type { UatMove, UatProgress, UatSortedCard, UatTriage } from "@/types/deploy";

/** The query parameter of the New Version screen that carries the tickets to mark (their identifiers). */
const TICKETS_PARAM = "tickets";

/** The New Version screen of the project with *tickets* marked. */
export function newVersionPath(slug: string, tickets: readonly string[]): string {
  const path = `/projects/${slug}/versions/new`;
  return tickets.length ? `${path}?${TICKETS_PARAM}=${tickets.map(encodeURIComponent).join(",")}` : path;
}

/** The tickets the New Version screen was opened with. */
export function ticketsAsked(search: URLSearchParams): string[] {
  return (search.get(TICKETS_PARAM) ?? "")
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean);
}

/** The tickets of every card whose step is the new version, each once, in the order of the cards. */
export function newVersionTickets(triage: UatTriage | null | undefined): string[] {
  const cards = (triage?.cards ?? []).filter((card) => card.step === "new_version");
  return [...new Set(cards.flatMap((card) => card.tickets ?? []))];
}

/** The sorted card of *version*'s guide titled *title* — none for a card with nothing to sort. */
export function sortedCardOf(
  triage: UatTriage | null | undefined,
  version: string,
  title: string,
): UatSortedCard | undefined {
  return (triage?.cards ?? []).find((card) => card.version_number === version && card.title === title);
}

/** The mark „Vyskúša sa v PROD“ of the card titled *title* in its version's progress. */
export function moveOf(progress: UatProgress | undefined, title: string): UatMove | undefined {
  return (progress?.moved ?? []).find((move) => move.item === title);
}
