// DEV-1329 — the words of the cockpit's proposal of a new version and what the person changed in it.
//
// Director 01.01.2027: „Musíme otočiť pohľad. Používateľ označí čo chce urobiť a kokpit sám navrhne či to bude riadna
// alebo rýchla oprava.“ The rule lives in the backend (version_proposal); the screen shows the proposal, and which
// fields the person changed — each needs its reason, which the backend checks again.
import type { components } from "@/services/api/pipeline.generated";
import type { WorkKind } from "@/lib/workKind";

export type VersionProposal = components["schemas"]["VersionProposalRead"];
export type ProposalChoice = components["schemas"]["ProposalChoice"];
export type VersionKind = ProposalChoice["kind"];
export type ProposalField = "kind" | "version_number" | "work_kind" | "upgrades";

export const KIND_WORDS: Record<VersionKind, string> = { version: "Riadna verzia", fast_fix: "Rýchla oprava" };
export const FIELD_WORDS: Record<ProposalField, string> = {
  kind: "Druh",
  version_number: "Číslo",
  work_kind: "Druh práce",
  upgrades: "Povýšenia",
};

/** What the person changed on „Zmeniť“ — a field not here is as proposed. */
export interface ChoiceEdits {
  kind?: VersionKind;
  /** The number of a regular version; a fast fix has the number of its finished version. */
  regularNumber?: string;
  workKind?: WorkKind;
  upgrades?: string[];
}

/** What would be founded: the proposal with the person's changes. */
export function chosenOf(proposal: VersionProposal, edits: ChoiceEdits): ProposalChoice {
  const kind = edits.kind ?? proposal.kind.value;
  return {
    kind,
    version_number:
      kind === "fast_fix" ? (proposal.fast_fix_number?.value ?? "") : (edits.regularNumber ?? proposal.regular_number.value),
    work_kind: edits.workKind ?? proposal.work_kind.value,
    upgrades: edits.upgrades ?? proposal.upgrades.map((u) => u.package),
  };
}

function sameSet(a: string[], b: string[]): boolean {
  return [...a].sort().join("\n") === [...b].sort().join("\n");
}

/** The fields the choice differs in from the proposal — the number of the kind chosen (a fast fix has its own). */
export function changedFields(proposal: VersionProposal, chosen: ProposalChoice): ProposalField[] {
  const proposedNumber = (chosen.kind === "fast_fix" ? proposal.fast_fix_number : proposal.regular_number)?.value;
  const changed: [ProposalField, boolean][] = [
    ["kind", chosen.kind !== proposal.kind.value],
    ["version_number", chosen.version_number !== proposedNumber],
    ["work_kind", chosen.work_kind !== proposal.work_kind.value],
    ["upgrades", !sameSet(chosen.upgrades, proposal.upgrades.map((u) => u.package))],
  ];
  return changed.filter(([, differs]) => differs).map(([field]) => field);
}
