// DEV-537, DEV-716 — the light of an open build and whether it waits on the person, the same in the strip of work in
// progress and on the board of Projekty. DEV-1038 — the light is whose turn it is (a sign beside the step's icon), no
// longer a coloured dot.
import type { Turn } from "@/lib/projectSigns";
import type { OpenVersionStanding } from "@/services/api/standing";

export type Light = { label: string; turn: Turn };

const LIGHTS: Record<string, Light> = {
  agent_working: { label: "agent pracuje", turn: "working" },
  awaiting_manazer: { label: "čaká na teba", turn: "person" },
  blocked: { label: "zastavená", turn: "blocked" },
  paused: { label: "pozastavená", turn: "paused" },
};
/** DEV-571: a build waiting on another project's version — nothing for the person to press, so not „čaká na teba“. */
const waitsOn = (project: string): Light => ({ label: `čaká na ${project}`, turn: "waits" });
/** DEV-663: a build waiting for its checks on GitHub — the cockpit goes on by itself, so not „čaká na teba“ either. */
const WAITS_ON_CHECKS: Light = { label: "čaká na GitHub", turn: "waits" };
/**
 * DEV-1104: the Staviteľ and Poradca agree on where the build stopped (DEV-540) — it stands `blocked` or awaits the
 * Manažér, yet nothing is his to press until they agree or leave it to him; not „zastavená“, not „čaká na teba“.
 * Director 30.12.2026: „…na hornej lište je červený krížik, čo je také vystrašujúce a zmätúce, prosím zmeniť ikonu
 * počas takej komunikácie na niečo, čo hovorí o tom že agenti komunikujú“.
 */
const AGENTS_CONFER: Light = { label: "agenti sa radia", turn: "agents" };
/** Whom the build waits on, when it is not a person. */
const waitsOnNoPerson = (version: OpenVersionStanding): Light | null =>
  version.waits_on
    ? waitsOn(version.waits_on)
    : version.waits_on_checks
      ? WAITS_ON_CHECKS
      : version.agreement_running
        ? AGENTS_CONFER
        : null;
/** The states in which the build waits on the person — counted in „čaká na teba“. */
const WAITS_ON_PERSON = new Set(["awaiting_manazer", "blocked"]);

/** The light a build shows: whom it waits on when not a person, else its state. */
export function lightOf(version: OpenVersionStanding): Light {
  return waitsOnNoPerson(version) ?? LIGHTS[version.status] ?? { label: version.status, turn: "paused" };
}

/** The build waits on the person — counted in „čaká na teba“. */
export function waitsOnPerson(version: OpenVersionStanding): boolean {
  return WAITS_ON_PERSON.has(version.status) && !waitsOnNoPerson(version);
}
