// DEV-537, DEV-716 — the light of an open build and whether it waits on the person, the same in the strip of work in
// progress and on the board of Projekty.
import type { OpenVersionStanding } from "@/services/api/standing";

export type Light = { label: string; dot: string };

const LIGHTS: Record<string, Light> = {
  agent_working: { label: "agent pracuje", dot: "bg-[var(--color-status-success)]" },
  awaiting_manazer: { label: "čaká na teba", dot: "bg-[var(--color-status-warning)]" },
  blocked: { label: "zastavená", dot: "bg-[var(--color-status-error)]" },
  paused: { label: "pozastavená", dot: "bg-[var(--color-text-muted)]" },
};
/** DEV-571: a build waiting on another project's version — nothing for the person to press, so not „čaká na teba“. */
const waitsOn = (project: string): Light => ({ label: `čaká na ${project}`, dot: "bg-[var(--color-status-info)]" });
/** DEV-663: a build waiting for its checks on GitHub — the cockpit goes on by itself, so not „čaká na teba“ either. */
const WAITS_ON_CHECKS: Light = { label: "čaká na GitHub", dot: "bg-[var(--color-status-info)]" };
/** Whom the build waits on, when it is not a person. */
const waitsOnNoPerson = (version: OpenVersionStanding): Light | null =>
  version.waits_on ? waitsOn(version.waits_on) : version.waits_on_checks ? WAITS_ON_CHECKS : null;
/** The states in which the build waits on the person — counted in „čaká na teba“. */
const WAITS_ON_PERSON = new Set(["awaiting_manazer", "blocked"]);

/** The light a build shows: whom it waits on when not a person, else its state. */
export function lightOf(version: OpenVersionStanding): Light {
  return waitsOnNoPerson(version) ?? LIGHTS[version.status] ?? { label: version.status, dot: "bg-[var(--color-text-muted)]" };
}

/** The build waits on the person — counted in „čaká na teba“. */
export function waitsOnPerson(version: OpenVersionStanding): boolean {
  return WAITS_ON_PERSON.has(version.status) && !waitsOnNoPerson(version);
}
