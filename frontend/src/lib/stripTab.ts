// DEV-976 — what a project's one tab in the strip „Rozpracované“ says and lights: the step its newest version stands at
// on its way to PROD. 28.12.2026 the Director: „projekt nemôže mať súčasne niekoľko stavov … záložka projektu vždy bude
// zobrazený len raz a z horného pásiku zmizne po nasadení do PROD.“
import { PHASE_LABELS, type BuildPhase } from "@/components/cockpit/labels";
import { lightOf, waitsOnPerson, type Light } from "@/lib/buildLight";
import type { StripTab } from "@/services/api/standing";

/**
 * DEV-1038 — Tester UAT is an agent too: while it tries the cards the agent works; in line for its turn, it waits.
 * DEV-1333 — paused by an update of NEX Studio Visual at a card's boundary, it does not work: it goes on by itself.
 */
const SKUSAC: Record<NonNullable<StripTab["skusac"]>, Light> = {
  running: { label: "pracuje Tester UAT", turn: "working" },
  queued: { label: "Tester UAT čaká v rade", turn: "waits" },
  paused: { label: "Tester UAT sa pozastavil pre aktualizáciu NEX Studio Visual a po nej pokračuje sám", turn: "paused" },
};
/** On UAT or on its way to PROD with no agent at work — the deploy, the test or the acceptance is the person's. */
const PERSON: Light = { label: "čaká na teba", turn: "person" };

/** DEV-1038 — the tab's step: its build's stage while it is built, else the step after the build. */
export function tabStep(tab: StripTab): string {
  return tab.build ? tab.build.stage : tab.step;
}

/** DEV-1038 — whose turn it is at the tab's step, in words. */
export function tabTurn(tab: StripTab): Light {
  if (tab.build) return lightOf(tab.build);
  return tab.skusac ? SKUSAC[tab.skusac] : PERSON;
}

/** The tab's second line: the one step the project stands at. */
export function tabLine(tab: StripTab): string {
  switch (tab.step) {
    case "build": {
      const build = tab.build!;
      return `${PHASE_LABELS[build.stage as BuildPhase] ?? build.stage} · ${lightOf(build).label}`;
    }
    case "uat_deploy":
      return "Čaká na nasadenie do UAT";
    case "uat_test":
      if (tab.customers_on_uat > 1) {
        return `Skúška v UAT · akceptované ${tab.customers_accepted} z ${tab.customers_on_uat} zákazníkov`;
      }
      return tab.tested != null && tab.total
        ? `Skúška v UAT ${tab.customer_name} · otestované ${tab.tested} z ${tab.total}`
        : `V UAT ${tab.customer_name} · čaká na skúšku`;
    case "prod_deploy":
      // DEV-1130 — when the deploy to PROD would be refused at every customer that accepted, the line says why
      // („čaká na NEX DualBook v PROD“), not that it waits for the deploy.
      return `Akceptované · ${tab.prod_blocked ?? "čaká na nasadenie do PROD"}`;
  }
}

/** The project waits on the person — counted once in „čaká na teba“. */
export function tabWaitsOnPerson(tab: StripTab): boolean {
  return tab.build ? waitsOnPerson(tab.build) : false;
}
