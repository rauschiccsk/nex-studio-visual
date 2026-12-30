// DEV-1038 — what happens to a project, as two signs: the icon of the step its newest version stands at, and beside it
// whose turn it is. One table for the strip „Rozpracované“ and the board of Projekty. 29.12.2026 the Director: „Hore na
// lište máme označené jednotlivé aplikácie s farebnou bodkou, a toto neodzrkadluje mi čo sa deje s projektom. Chcel by
// som aby sme na to používali radšej rôzne ikonky z ktorého je jednoznačne jasné čo presne sa deje s daným projektom,
// plus nejaký znak ak agent pracuje a nejaký znak keď čaká.“
import {
  Archive,
  BellRing,
  CircleHelp,
  ClipboardList,
  Code2,
  FlaskConical,
  Hourglass,
  Loader2,
  MessagesSquare,
  OctagonX,
  Package,
  Palette,
  Pause,
  PenTool,
  Rocket,
  ShieldCheck,
  type LucideIcon,
} from "lucide-react";

import { PHASE_LABELS } from "@/components/cockpit/labels";

/** Where a project stands on its way to PROD — a step of its build, or of its newest version after the build. */
type StepKey =
  | "priprava"
  | "navrh"
  | "vizual"
  | "programovanie"
  | "verifikacia"
  | "uat_deploy"
  | "uat_test"
  | "prod_deploy";

/**
 * Whose turn it is: an agent works (Tester UAT too), the agents confer (the Staviteľ and Poradca agree, DEV-1104), the
 * person, someone else (GitHub, another project, the line of Tester), a build stopped or paused, a project in the
 * archive.
 */
export type Turn = "working" | "agents" | "person" | "waits" | "blocked" | "paused" | "archived";

export interface StepSign {
  Icon: LucideIcon;
  label: string;
}

export interface TurnSign {
  Icon: LucideIcon;
  /** The colour — only the turn has one (DEV-1038 point 4). */
  tone: string;
  spin?: boolean;
}

/** Every step's sign. @internal — exported for its test. */
export const STEP_SIGNS: Record<StepKey, StepSign> = {
  priprava: { Icon: ClipboardList, label: PHASE_LABELS.priprava },
  navrh: { Icon: PenTool, label: PHASE_LABELS.navrh },
  vizual: { Icon: Palette, label: PHASE_LABELS.vizual },
  programovanie: { Icon: Code2, label: PHASE_LABELS.programovanie },
  verifikacia: { Icon: ShieldCheck, label: PHASE_LABELS.verifikacia },
  uat_deploy: { Icon: Package, label: "Nasadenie do UAT" },
  uat_test: { Icon: FlaskConical, label: "Skúška v UAT" },
  prod_deploy: { Icon: Rocket, label: "Nasadenie do PROD" },
};

export const TURN_SIGNS: Record<Turn, TurnSign> = {
  working: { Icon: Loader2, tone: "text-[var(--color-status-success)]", spin: true },
  // DEV-1104 — two agents in conversation, in the blue of the agreement's bar: nothing stopped, nothing for the person.
  // Director 30.12.2026: „…zmeniť ikonu počas takej komunikácie na niečo, čo hovorí o tom že agenti komunikujú“.
  agents: { Icon: MessagesSquare, tone: "text-[var(--color-status-info)]" },
  person: { Icon: BellRing, tone: "text-[var(--color-status-warning)]" },
  waits: { Icon: Hourglass, tone: "text-[var(--color-status-info)]" },
  blocked: { Icon: OctagonX, tone: "text-[var(--color-status-error)]" },
  paused: { Icon: Pause, tone: "text-[var(--color-text-muted)]" },
  archived: { Icon: Archive, tone: "text-[var(--color-text-muted)]" },
};

/** The sign of a step — a stage the table does not know keeps its own name under a question mark. */
export function stepSign(step: string): StepSign {
  return STEP_SIGNS[step as StepKey] ?? { Icon: CircleHelp, label: step };
}
