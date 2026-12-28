// DEV-976 — what a project's one tab in the strip „Rozpracované“ says and lights: the step its newest version stands at
// on its way to PROD. 28.12.2026 the Director: „projekt nemôže mať súčasne niekoľko stavov … záložka projektu vždy bude
// zobrazený len raz a z horného pásiku zmizne po nasadení do PROD.“
import { PHASE_LABELS, type BuildPhase } from "@/components/cockpit/labels";
import { lightOf, waitsOnPerson } from "@/lib/buildLight";
import type { StripTab } from "@/services/api/standing";

/** On UAT or on its way to PROD — the cockpit waits on a deploy or a test, not on the build. */
const ON_ITS_WAY = "bg-[var(--color-status-info)]";

/** The tab's light — the build's own while it is built. */
export function tabDot(tab: StripTab): string {
  return tab.build ? lightOf(tab.build).dot : ON_ITS_WAY;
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
      return "Akceptované · čaká na nasadenie do PROD";
  }
}

/** The project waits on the person — counted once in „čaká na teba“. */
export function tabWaitsOnPerson(tab: StripTab): boolean {
  return tab.build ? waitsOnPerson(tab.build) : false;
}
