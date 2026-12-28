// DEV-568 — whether the Vizuál's link and its list of what to check may stand in the conversation. Director 30.11.2026:
// „zoznam čo treba pozrieť vo vizuály vypisuje skôr než je vizuál hotový“. DEV-875: and while the preview is down, the
// conversation says so instead of „pripravuje sa“ — the strip above it already does.
import type { VizualPreview } from "@/services/api/pipeline";

/** Where the preview stands for the conversation (DEV-875): ``ready`` — outside the Vizuál step always, in it once the
 *  live preview runs (or none is needed — the agent's mockup is the preview); ``down`` — it fails, stopped or is
 *  missing, and waiting does not mend it (the strip „Živý náhľad“ starts it again); ``preparing`` — otherwise (starting,
 *  or not asked yet). */
export type VizualPreviewStanding = "ready" | "preparing" | "down";

export function vizualPreviewStanding(stage: string | null | undefined, preview: VizualPreview | null): VizualPreviewStanding {
  if (stage !== "vizual" || preview?.needed === false || preview?.state === "running") return "ready";
  if (preview?.state === "failing" || preview?.state === "stopped" || preview?.state === "missing") return "down";
  return "preparing";
}
