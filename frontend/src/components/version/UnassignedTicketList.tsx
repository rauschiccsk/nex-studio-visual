// UnassignedTicketList — „Nezaradené tikety projektu“ (DEV-1109): every open ticket of the project no version solves
// yet, with its identifier linked to Plane, its title, its column and who works on it, each to be picked; DEV-1329: its
// type, work kind, whether a test in UAT filed it, and a version's brief said to be no work.
//
// Director 30.12.2026: „Pri zakladaní novej verzie, je nepohodlné skákať z Verzie do Plane tiketov zaradiť tam tikety a
// potom naspäť do Verzie. Spravme to tak, že kokpit na obrazovke, kde zakladáme novú verziu ponúkne nezaradené tikety,
// ktoré je možné zaradiť do danej verzie“. One list on „Nová verzia“ (a version and a fast fix) and on the page of a
// fast fix that has not started; the caller says what the picked tickets become and adds its action under the list.
import type { ReactNode } from "react";
import { ExternalLink } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import type { PlaneTicket } from "@/services/api/planeTickets";
import type { HumanError } from "@/services/apiError";

interface Props {
  tickets: PlaneTicket[] | null;
  error: HumanError | null;
  picked: string[];
  onPickedChange: (picked: string[]) => void;
  /** What the picked tickets become — said under the heading. */
  hint: string;
  disabled?: boolean;
  children?: ReactNode;
}

/** DEV-1329 — a ticket the cockpit filed from a test in UAT, by what it reports. */
const UAT_ORIGIN: Record<NonNullable<PlaneTicket["uat_origin"]>, string> = {
  broken: "Nefunguje v UAT",
  preparation: "Chýba príprava v UAT",
};

const badge = "rounded bg-[var(--color-surface-hover)] px-1.5 py-0.5 text-[10px] text-[var(--color-text-secondary)]";

/** Said when no open ticket is left to put in — whether the project has none or every one is in a version. */
const NO_UNASSIGNED_TICKET = "Projekt nemá otvorený tiket, ktorý by ešte nebol zaradený v niektorej verzii.";

export default function UnassignedTicketList({ tickets, error, picked, onPickedChange, hint, disabled, children }: Props) {
  function toggle(issueId: string, on: boolean) {
    onPickedChange(on ? [...picked, issueId] : picked.filter((id) => id !== issueId));
  }

  return (
    <section aria-label="Nezaradené tikety projektu" className="space-y-2">
      <div>
        <div className="text-sm font-medium text-[var(--color-text-secondary)]">Nezaradené tikety projektu</div>
        <p className="text-[11px] text-[var(--color-text-muted)]">{hint}</p>
      </div>
      {tickets === null && !error && <p className="text-xs text-[var(--color-text-muted)]">Načítavam tikety z Plane…</p>}
      <ErrorNote error={error} />
      {tickets !== null && tickets.length === 0 && (
        <p className="text-xs text-[var(--color-text-muted)]">{NO_UNASSIGNED_TICKET}</p>
      )}
      {tickets !== null && tickets.length > 0 && (
        <ul className="divide-y divide-[var(--color-border-default)] rounded-lg border border-[var(--color-border-default)]">
          {tickets.map((t) => {
            const id = `unassigned-ticket-${t.issue_id}`;
            return (
              <li key={t.issue_id} className="flex items-start gap-2 px-3 py-2">
                {/* A checkbox is touched through its label — 24 px under a finger (DEV-1102). */}
                <label className="mt-0.5 inline-flex shrink-0 items-center justify-center pointer-coarse:min-h-6 pointer-coarse:min-w-6">
                  <input
                    id={id}
                    type="checkbox"
                    aria-label={`${t.identifier} — ${t.title}`}
                    checked={picked.includes(t.issue_id)}
                    disabled={disabled}
                    onChange={(e) => toggle(t.issue_id, e.target.checked)}
                  />
                </label>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <a
                      href={t.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-mono text-xs text-[var(--color-accent-text)] pointer-coarse:min-h-6 pointer-coarse:min-w-6"
                    >
                      {t.identifier}
                      <ExternalLink className="h-3 w-3" aria-hidden="true" />
                    </a>
                    <span className={badge}>{t.state}</span>
                    {/* DEV-1329: what decides the proposal — the type, the work kind and whether a test in UAT filed it. */}
                    {t.ticket_type && <span className={badge}>{t.ticket_type}</span>}
                    {t.work_kind_label && <span className={badge}>{t.work_kind_label}</span>}
                    {t.uat_origin && <span className={badge}>{UAT_ORIGIN[t.uat_origin]}</span>}
                  </div>
                  <label htmlFor={id} className="block text-sm text-[var(--color-text-primary)]">
                    {t.title}
                  </label>
                  <div className="text-xs text-[var(--color-text-muted)]">
                    Robí: {t.doer ? <span className="text-[var(--color-role-name,currentColor)]">{t.doer}</span> : "—"}
                  </div>
                  {t.brief_of && (
                    <div className="text-xs text-[var(--color-state-warning-fg)]">
                      Zadanie verzie {t.brief_of} — nie je to práca pre novú verziu.
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {children}
    </section>
  );
}
