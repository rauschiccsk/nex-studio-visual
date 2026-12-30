// TicketNotices — what putting tickets into a version said (DEV-455, DEV-1109): which went in, and the sentence of each
// one Plane did not move (``plane_warning``) — the link is saved, only Plane did not follow.
import type { TicketNotice } from "@/lib/versionTickets";

export default function TicketNotices({ notices }: { notices: TicketNotice[] }) {
  if (notices.length === 0) return null;
  return (
    <div role="status" aria-label="Zaradenie tiketov" className="space-y-1">
      {notices.map((n) => (
        <p
          key={n.text}
          className={`text-xs ${n.warning ? "text-[var(--color-state-warning-fg)]" : "text-[var(--color-text-secondary)]"}`}
        >
          {n.text}
        </p>
      ))}
    </div>
  );
}
