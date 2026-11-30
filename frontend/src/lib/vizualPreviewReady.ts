// DEV-568 — whether the Vizuál's link and its list of what to check may stand in the conversation. Director 30.11.2026:
// „zoznam čo treba pozrieť vo vizuály vypisuje skôr než je vizuál hotový“.
import type { VizualPreview } from "@/services/api/pipeline";

/** Outside the Vizuál step always; in it, once the live preview runs (or none is needed — the agent's mockup is the
 *  preview). Not yet asked counts as not running. */
export function vizualPreviewReady(stage: string | null | undefined, preview: VizualPreview | null): boolean {
  return stage !== "vizual" || preview?.needed === false || preview?.state === "running";
}
