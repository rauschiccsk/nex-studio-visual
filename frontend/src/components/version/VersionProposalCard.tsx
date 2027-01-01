// VersionProposalCard — „Návrh NEX Studio Visual“ on „Nová verzia“ (DEV-1329): the kind, the number, the work kind and
// the upgrades the cockpit proposes for the tickets marked, each with its reason. „Zmeniť“ opens the fields; every field
// changed asks for the reason, without which nothing is founded.
//
// Director 01.01.2027: „Musíme otočiť pohľad. Používateľ označí čo chce urobiť a kokpit sám navrhne či to bude riadna
// alebo rýchla oprava.“
import type { ReactNode } from "react";

import UpgradeReleaseNotes from "@/components/controlCenter/UpgradeReleaseNotes";
import WorkKindChoice from "@/components/common/WorkKindChoice";
import { WORK_KIND_OPTIONS } from "@/lib/workKind";
import {
  FIELD_WORDS,
  KIND_WORDS,
  type ProposalChoice,
  type ProposalField,
  type VersionKind,
  type VersionProposal,
} from "@/lib/versionProposal";

const FAST_FIX_NEEDS_A_FINISHED_VERSION = "Rýchla oprava opravuje hotovú verziu — projekt ešte žiadnu nemá.";

const inputCls =
  "w-full rounded-lg border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 py-1.5 text-sm text-[var(--color-text-primary)] placeholder-[var(--color-text-muted)] focus:outline-none focus:border-primary-500";

interface Props {
  proposal: VersionProposal;
  chosen: ProposalChoice;
  changed: ProposalField[];
  reasons: Partial<Record<ProposalField, string>>;
  editing: boolean;
  disabled?: boolean;
  onKind: (kind: VersionKind) => void;
  onNumber: (number: string) => void;
  onWorkKind: (kind: ProposalChoice["work_kind"]) => void;
  onUpgrades: (packages: string[]) => void;
  onReason: (field: ProposalField, reason: string) => void;
}

function workKindWords(kind: ProposalChoice["work_kind"]): string {
  return WORK_KIND_OPTIONS.find((o) => o.value === kind)?.label ?? kind;
}

function Row({ field, value, reason, children }: { field: ProposalField; value: string; reason: string; children?: ReactNode }) {
  return (
    <div className="py-2">
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="w-24 shrink-0 text-xs font-medium text-[var(--color-text-secondary)]">{FIELD_WORDS[field]}</span>
        <span className="text-sm font-medium text-[var(--color-text-primary)]">{value}</span>
      </div>
      <p className="text-xs text-[var(--color-text-muted)]">{reason}</p>
      {children}
    </div>
  );
}

function ReasonInput({
  field,
  value,
  onChange,
  disabled,
}: {
  field: ProposalField;
  value: string;
  onChange: (text: string) => void;
  disabled?: boolean;
}) {
  return (
    <label className="mt-1 block text-xs text-[var(--color-state-warning-fg)]">
      Prečo meníš {FIELD_WORDS[field].toLowerCase()}? *
      <input
        type="text"
        lang="sk"
        spellCheck={true}
        value={value}
        disabled={disabled}
        aria-label={`Dôvod zmeny: ${FIELD_WORDS[field]}`}
        onChange={(e) => onChange(e.target.value)}
        className={`${inputCls} mt-0.5`}
      />
    </label>
  );
}

export default function VersionProposalCard({
  proposal,
  chosen,
  changed,
  reasons,
  editing,
  disabled,
  onKind,
  onNumber,
  onWorkKind,
  onUpgrades,
  onReason,
}: Props) {
  const reason = (field: ProposalField) =>
    changed.includes(field) ? (
      <ReasonInput field={field} value={reasons[field] ?? ""} onChange={(t) => onReason(field, t)} disabled={disabled} />
    ) : null;
  const taken = new Set(chosen.upgrades);

  return (
    <section aria-label="Návrh NEX Studio Visual" className="rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-4">
      <div className="text-sm font-semibold text-[var(--color-text-primary)]">Návrh NEX Studio Visual</div>
      <div className="divide-y divide-[var(--color-border-default)]">
        <Row field="kind" value={KIND_WORDS[chosen.kind]} reason={proposal.kind.reason}>
          {editing && (
            <div className="mt-1 flex flex-wrap gap-4 text-sm">
              {(["version", "fast_fix"] as VersionKind[]).map((kind) => (
                <label
                  key={kind}
                  className="inline-flex items-center gap-2"
                  title={kind === "fast_fix" && !proposal.fast_fix_number ? FAST_FIX_NEEDS_A_FINISHED_VERSION : undefined}
                >
                  <input
                    type="radio"
                    name="proposal-kind"
                    checked={chosen.kind === kind}
                    disabled={disabled || (kind === "fast_fix" && !proposal.fast_fix_number)}
                    onChange={() => onKind(kind)}
                  />
                  {KIND_WORDS[kind]}
                </label>
              ))}
            </div>
          )}
          {editing && !proposal.fast_fix_number && (
            <p className="mt-1 text-[11px] text-[var(--color-text-muted)]">{FAST_FIX_NEEDS_A_FINISHED_VERSION}</p>
          )}
          {reason("kind")}
        </Row>
        <Row
          field="version_number"
          value={chosen.version_number}
          reason={(chosen.kind === "fast_fix" ? proposal.fast_fix_number : proposal.regular_number)?.reason ?? ""}
        >
          {editing && chosen.kind === "version" && (
            <input
              type="text"
              aria-label="Číslo verzie"
              autoComplete="off"
              spellCheck={false}
              value={chosen.version_number}
              disabled={disabled}
              onChange={(e) => onNumber(e.target.value.trim())}
              className={`${inputCls} mt-1 max-w-40 font-mono`}
            />
          )}
          {editing && chosen.kind === "fast_fix" && (
            <p className="mt-1 text-[11px] text-[var(--color-text-muted)]">
              Číslo rýchlej opravy určuje posledná hotová verzia — zmeniť sa nedá.
            </p>
          )}
          {reason("version_number")}
        </Row>
        <Row field="work_kind" value={workKindWords(chosen.work_kind)} reason={proposal.work_kind.reason}>
          {editing && (
            <div className="mt-1">
              <WorkKindChoice name="proposal-work-kind" value={chosen.work_kind} onChange={onWorkKind} disabled={disabled} />
            </div>
          )}
          {reason("work_kind")}
        </Row>
        <Row
          field="upgrades"
          value={proposal.upgrades.length === 0 ? "žiadne" : chosen.upgrades.length === 0 ? "bez povýšenia" : `${chosen.upgrades.length} z ${proposal.upgrades.length}`}
          reason={proposal.upgrades.length === 0 ? "Knižnice projektu sú aktuálne." : "Povýšenia, ktoré projekt má k dispozícii, navrhujem prijať."}
        >
          {proposal.upgrades.map((u) => (
            <div key={u.package} className="mt-2 rounded-lg border border-[var(--color-border-default)] p-2">
              <label className="flex items-start gap-2 text-sm text-[var(--color-text-primary)]">
                {editing && (
                  <input
                    type="checkbox"
                    className="mt-1"
                    aria-label={`Prijať povýšenie ${u.label}`}
                    checked={taken.has(u.package)}
                    disabled={disabled}
                    onChange={(e) =>
                      onUpgrades(e.target.checked ? [...chosen.upgrades, u.package] : chosen.upgrades.filter((p) => p !== u.package))
                    }
                  />
                )}
                <span>
                  {u.label}: <span className="font-mono">{u.current}</span> → <span className="font-mono">{u.target}</span>
                  {!taken.has(u.package) && <span className="text-[var(--color-text-muted)]"> — neprijmeš</span>}
                </span>
              </label>
              <p className="mt-0.5 text-xs text-[var(--color-text-muted)]">{u.reason}</p>
              <details className="mt-1">
                <summary className="cursor-pointer text-[11px] text-[var(--color-text-muted)]">Čo povýšenie prinesie</summary>
                <div className="mt-1">
                  <UpgradeReleaseNotes changelog={u.changelog ?? []} summary={u.summary} />
                </div>
              </details>
            </div>
          ))}
          {reason("upgrades")}
        </Row>
      </div>
      {proposal.notes.length > 0 && (
        <ul aria-label="Poznámky k tiketom" className="mt-2 space-y-1 text-xs text-[var(--color-state-warning-fg)]">
          {proposal.notes.map((n) => (
            <li key={`${n.identifier}-${n.text}`}>
              <span className="font-mono">{n.identifier}</span>: {n.text}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
