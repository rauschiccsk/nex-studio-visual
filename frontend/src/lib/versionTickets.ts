// DEV-455, DEV-1109 — which ticket of the project may still go into a version: the rule of „Zaradiť do verzie“ on the
// „Plane tikety“ tab, read as well by „Nová verzia“ and by the page of a fast fix that has not started — one rule, so the
// screens never offer different tickets. And what putting tickets in said, as sentences for the Manažér.
import type { PlaneTicket, VersionTicket } from "@/services/api/planeTickets";

/** Open, solved by no version and no fast fix started from it (DEV-122) — one ticket goes one way. */
export function goesIntoAVersion(ticket: PlaneTicket): boolean {
  return !ticket.closed && !ticket.fix_version && !ticket.in_version;
}

/** A sentence about tickets put in — a warning when Plane did not follow (the link is saved). */
export interface TicketNotice {
  text: string;
  warning: boolean;
}

/** The founding's tickets as sentences: the identifiers with what they become (``said``), then each warning. */
export function foundedNotices(tickets: VersionTicket[] | undefined, said: string): TicketNotice[] {
  if (!tickets?.length) return [];
  return [
    { text: `Zaradené tikety: ${tickets.map((t) => t.identifier).join(", ")} — ${said}`, warning: false },
    ...tickets.flatMap((t) => (t.plane_warning ? [{ text: t.plane_warning, warning: true }] : [])),
  ];
}
