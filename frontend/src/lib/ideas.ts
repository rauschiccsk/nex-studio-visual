// Nápady (DEV-318) — what the screens say about an idea and where its outcome leads.

import type { Idea } from "@/types/poradca";

/** The address of the form Nový projekt opened from an idea names the idea and the answer whose brief prefills it. */
export const IDEA_PARAM = "napad";
export const ANSWER_PARAM = "odpoved";

/** Where the form Nový projekt is opened from an idea — it reads both and prefills itself from the answer's brief. */
export function newProjectFromIdea(ideaId: string, messageId: string): string {
  return `/projects/new?${new URLSearchParams({ [IDEA_PARAM]: ideaId, [ANSWER_PARAM]: messageId }).toString()}`;
}

/** How the list names where an idea stands (the backend derives it — `ideas.state`). */
export function ideaStateLabel(
  idea: Pick<Idea, "state" | "outcome_project_name" | "outcome_project_slug">,
): string {
  switch (idea.state) {
    case "brief_ready":
      return "Zadanie hotové";
    case "founded":
      return `Založený ako ${idea.outcome_project_name ?? idea.outcome_project_slug ?? "projekt"}`;
    case "added":
      return `Pridaný do ${idea.outcome_project_name ?? idea.outcome_project_slug ?? "projektu"}`;
    default:
      return "Rozpracovaný";
  }
}

/** DEV-580 — a new talk waits for what it is about before its first message. */
export const CHOOSE_SUBJECT = "Najprv vyber vyššie, či ide o nový projekt, alebo o zmenu projektu.";

/** DEV-580 — what the talk is about, named first wherever the talk is shown: the existing project it changes, or a new
 *  project. Director 01.12.2026: „na tejto obrazovke nie je na prvý pohľad (intuitívne) vidno, že ktorou aplikáciou
 *  pracujem“. */
export function ideaSubject(idea: Pick<Idea, "project_name" | "project_slug">): string {
  const project = idea.project_name ?? idea.project_slug;
  return project ? `Zmena projektu ${project}` : "Nový projekt";
}

/** DEV-580 — the line under the talk's name in the list: its project first, then where it stands. */
export function ideaListLine(
  idea: Pick<Idea, "project_name" | "project_slug" | "state" | "outcome_project_name" | "outcome_project_slug">,
  rest: string,
): string {
  const project = idea.project_name ?? idea.project_slug;
  return [project, ideaStateLabel(idea), rest].filter(Boolean).join(" · ");
}

/** DEV-581 — when the documents a Projektant's answer lists come into a project: a talk without a project of its own
 *  gets them at its end, not by „Stiahnuť do projektu“ (the server refuses it there). ``null`` once the talk went on
 *  in its project — there the button works. */
export function ideaReferencesWait(
  idea: Pick<
    Idea,
    "state" | "project_name" | "project_slug" | "outcome_project_name" | "outcome_project_slug" | "talk_in_project"
  >,
): string | null {
  if (idea.state === "founded" || idea.state === "added") {
    if (idea.talk_in_project) return null;
    const where = idea.outcome_project_name ?? idea.outcome_project_slug ?? "";
    return `Podklady patria do projektu ${where} — NEX Studio Visual ich tam sťahuje pri konci rozhovoru.`;
  }
  const project = idea.project_name ?? idea.project_slug;
  return project
    ? `Podklady stiahne NEX Studio Visual do projektu ${project}, keď zadanie pridáš tlačidlom „Pridať do projektu“.`
    : "Podklady stiahne NEX Studio Visual do nového projektu, keď ho založíš tlačidlom „Založiť projekt“.";
}

/** DEV-318 — what the project's page says about the idea it was founded from (`fromIdea` of its navigation state). */
export interface FromIdea {
  ideaId: string;
  title: string;
  ticket: string | null;
  ticketUrl: string | null;
  /** The brief did not reach the project (a refusal), or its ticket was not filed — the sentence why. */
  problem: string | null;
}

/** DEV-350 — the cockpit's own words in a follow-up idea: its first sentence and the place the person finishes it. */
const FOLLOW_UP_HEAD = "Nadväzuje na projekt ";
const FOLLOW_UP_ASK = "Čo potrebujem:";

/** DEV-350 — how a new idea that follows a founded project starts: the cockpit says which project and where its brief
 *  is, the person says what he needs; the Projektant reads the rest itself. */
export function followUpStart(
  idea: Pick<Idea, "title" | "outcome_project_name" | "outcome_project_slug">,
): string {
  return (
    `${FOLLOW_UP_HEAD}${idea.outcome_project_name} (${idea.outcome_project_slug}), ktorý vznikol z rozhovoru ` +
    `„${idea.title}“. Jeho zadanie je v dokumentácii projektu: docs/specs/versions/v0.1.0/customer-requirements.md.` +
    `\n\n${FOLLOW_UP_ASK}`
  );
}

/** DEV-350 — the name of a follow-up idea: the first line the person wrote after „Čo potrebujem:“, or the project it
 *  follows when he wrote nothing; ``null`` for an idea that follows no project (named by its first words). */
export function followUpTitle(text: string): string | null {
  if (!text.startsWith(FOLLOW_UP_HEAD)) return null;
  const ask = text.indexOf(FOLLOW_UP_ASK);
  const wanted =
    ask >= 0
      ? (
          text
            .slice(ask + FOLLOW_UP_ASK.length)
            .trim()
            .split("\n")[0] ?? ""
        ).trim()
      : "";
  if (wanted) return wanted;
  return `Nadväzuje na ${text.slice(FOLLOW_UP_HEAD.length).split(" (")[0]}`;
}
