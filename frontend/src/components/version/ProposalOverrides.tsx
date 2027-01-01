// ProposalOverrides — on the page of a version, what the person changed from the cockpit's proposal when he founded it,
// and why (DEV-1329). Nothing is shown for a version founded as proposed, or another way.
import { useEffect, useState } from "react";

import { getVersionProposalApi, type VersionProposalRecord } from "@/services/api/versions";
import { FIELD_WORDS, KIND_WORDS, type ProposalField, type VersionKind } from "@/lib/versionProposal";
import { WORK_KIND_OPTIONS } from "@/lib/workKind";

type Override = VersionProposalRecord["overrides"][number];

function words(field: string, value: Override["chosen"]): string {
  if (value == null) return "—";
  if (Array.isArray(value)) return value.length ? value.join(", ") : "bez povýšenia";
  if (field === "kind") return KIND_WORDS[value as VersionKind] ?? value;
  if (field === "work_kind") return WORK_KIND_OPTIONS.find((o) => o.value === value)?.label ?? value;
  return value;
}

export default function ProposalOverrides({ versionId }: { versionId: string }) {
  const [overrides, setOverrides] = useState<Override[]>([]);

  useEffect(() => {
    let live = true;
    getVersionProposalApi(versionId)
      .then((record) => {
        if (live) setOverrides(record?.overrides ?? []);
      })
      // The record is an addition to the page — without it the version is what it is.
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [versionId]);

  if (overrides.length === 0) return null;
  return (
    <section
      aria-label="Zmeny oproti návrhu"
      className="mb-4 rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-4 text-sm"
    >
      <div className="font-semibold text-[var(--color-text-primary)]">Pri založení zmenené oproti návrhu NEX Studio Visual</div>
      <ul className="mt-1 space-y-1">
        {overrides.map((o) => (
          <li key={o.field} className="text-[var(--color-text-secondary)]">
            <span className="font-medium text-[var(--color-text-primary)]">
              {FIELD_WORDS[o.field as ProposalField] ?? o.field}:
            </span>{" "}
            navrhnuté {words(o.field, o.proposed)}, zvolené {words(o.field, o.chosen)} — {o.reason}
          </li>
        ))}
      </ul>
    </section>
  );
}
