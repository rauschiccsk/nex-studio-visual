// How a Poradca answer is shown to a person (ICCINT-167). Pure functions — tests in `test_poradcaAnswer`.

import type { PoradcaVersionInfo } from "@/types/poradca";

/** Blocks from the Poradca charter (part 4) and the heading under which a person sees them. Cockpit makes buttons. */
const BLOCKS: { tag: string; heading: string }[] = [
  { tag: "pokyn-pre-agenta", heading: "Pokyn pre Staviteľa" },
  // Older answers carry the Zásobník's blocks (DEV-29); the Zásobník is gone (DEV-455) — they read as a plain request.
  { tag: "poziadavka-do-zasobnika", heading: "Požiadavka" },
  { tag: "poziadavka-na-novu-verziu", heading: "Požiadavka" },
  // DEV-119: a proposed ticket in Plane — the project's one carries its work kind and way as attributes.
  { tag: "tiket-nsv", heading: "Návrh tiketu pre NEX Studio Visual" },
  { tag: "tiket-projektu", heading: "Návrh tiketu projektu" },
  // DEV-218: the tickets the agent asked for — the cockpit attaches their content from Plane.
  { tag: "tiket-pre-agenta", heading: "Tiket pre Staviteľa" },
  // DEV-483: Poradca's word on one card when the cockpit asked about all of them at once (the summary reads it).
  { tag: "posudok", heading: "Posudok karty" },
];

/** DEV-83 — the link a marked choice becomes in the rendered answer (`#volba-3` names card 3, `#volba` no card); since
 * DEV-401 it reads as plain words there, and the choice is drawn green once at the end of the answer. */
export const CHOICE_HREF = "#volba";
const CHOICE_RE = /<volba(?:\s+karta="(\d{1,3})")?\s*>([\s\S]*?)<\/volba>/g;

/**
 * DEV-224 — green is what to pick: a card's option, or a short answer to the agent's question. A no-card choice longer
 * than this, or on more than one line, is the answer for the agent itself — drawn as a block and inserted with the
 * purple „Vložiť do Riadiaceho centra“ below the answer. 25.10.2026 Poradca put 2 505 characters between the tags and
 * the answer became one big green box; Director 26.10.2026: „zelené je to čo treba vybrať a dole má byť viditeľný
 * fialový button ako predtým“.
 * @internal — exported for its test.
 */
export const SHORT_ANSWER_MAX = 200;
const LONG_ANSWER_HEADING = "Odpoveď pre Staviteľa";

function isLongAnswer(text: string): boolean {
  return text.length > SHORT_ANSWER_MAX || text.includes("\n");
}

/** DEV-401 — whether the no-card choice *label* (as the server reads it) is the long answer of *content* — drawn as the
 * block „Odpoveď pre Staviteľa“ and inserted as the instruction, so it is no choice to draw green at the end. */
export function isLongAnswerChoice(content: string, label: string): boolean {
  for (const [, card, body] of content.matchAll(CHOICE_RE)) {
    if (!card && isLongAnswer((body ?? "").trim()) && plainChoice(body ?? "") === label) return true;
  }
  return false;
}

/** The answer for the agent Poradca marked as a choice but too long to be one — `null` when there is none. */
export function longAnswer(content: string): string | null {
  for (const [, card, body] of content.matchAll(CHOICE_RE)) {
    const text = (body ?? "").trim();
    if (!card && isLongAnswer(text)) return text;
  }
  return null;
}

/** A marked choice as the server reads it — whitespace collapsed. */
function plainChoice(text: string): string {
  return text.split(/\s+/).filter(Boolean).join(" ");
}

/** DEV-442 — the mark with which Poradca says its answer asks the person's consent (charter §5); the cockpit then offers
 *  „Súhlasím“ under it and never shows the mark itself. */
const CONSENT_RE = /<suhlas\s*\/>/g;

/** DEV-511/514 — the block listing documents from the internet; the cockpit shows the list under the answer. */
const PODKLADY_RE = /<podklady(?:\s[^>]*)?>[\s\S]*?<\/podklady>/g;

/** DEV-582 — the Projektant's brief (`zadanie-projektu` for a new project, `doplnenie-projektu projekt="…"` for an
 *  existing one): its tags become a heading and its content stays as written — headings and lists of a long brief read
 *  better than a quote. The renderer shows no HTML, so until 01.12.2026 the tags stood in the answer as text. */
const BRIEF_RE = /<(zadanie-projektu|doplnenie-projektu)((?:\s+[a-z-]+="[^"]*")*)\s*>\s*([\s\S]*?)\s*<\/\1>/g;

function briefHeading(tag: string, attributes: string): string {
  if (tag === "zadanie-projektu") return "Zadanie nového projektu";
  const project = /\bprojekt="([^"]*)"/.exec(attributes)?.[1]?.trim();
  return project ? `Zadanie pre projekt ${project}` : "Zadanie pre projekt";
}

/** DEV-442 — whether the answer asks the person's consent: Poradca marks it, the cockpit does not guess from the text. */
export function asksConsent(content: string | null | undefined): boolean {
  return !!content && new RegExp(CONSENT_RE.source).test(content);
}

/**
 * Answer text to display: blocks with tags turn into a quote with a heading. Without that the Markdown renderer
 * (it does not let HTML through) would discard them with the content and a person would not see what a button inserts.
 */
export function answerForDisplay(content: string): string {
  // DEV-514: the list of documents from the internet is drawn under the answer with what became of each — the raw
  // block in the text said it a second time, in tags.
  let out = content.replace(CONSENT_RE, "").replace(PODKLADY_RE, "");
  out = out.replace(BRIEF_RE, (_m, tag: string, attributes: string, body: string) => {
    return `\n**${briefHeading(tag, attributes)}:**\n\n${body.trim()}\n`;
  });
  for (const { tag, heading } of BLOCKS) {
    const re = new RegExp(`<${tag}(?:\\s[^>]*)?>\\s*([\\s\\S]*?)\\s*</${tag}>`, "g");
    out = out.replace(re, (_m, body: string) => {
      const quoted = body
        .trim()
        .split("\n")
        .map((line) => `> ${line}`)
        .join("\n");
      return `\n**${heading}:**\n\n${quoted}\n`;
    });
  }
  // DEV-83: a marked choice becomes a link the answer's renderer draws as a badge — DEV-224: a long answer for the
  // agent a headed quote, like an instruction.
  out = out.replace(CHOICE_RE, (_m, card: string | undefined, label: string) => {
    if (!card && isLongAnswer(label.trim())) {
      const quoted = label
        .trim()
        .split("\n")
        .map((line) => `> ${line}`)
        .join("\n");
      return `\n**${LONG_ANSWER_HEADING}:**\n\n${quoted}\n`;
    }
    const text = plainChoice(label);
    if (!text) return "";
    return `[${text.replace(/[\\[\]]/g, (c) => `\\${c}`)}](${CHOICE_HREF}${card ? `-${card}` : ""})`;
  });
  return out.trim();
}

/** What Poradca is doing right now — a verb for the tool. An unknown tool stays a name (better raw than invented). */
const STEP_VERBS: Record<string, string> = {
  Read: "Čítam",
  Grep: "Hľadám",
  Glob: "Prechádzam súbory",
  stavba: "Pozerám stav stavby",
  plan_uloh: "Pozerám plán úloh",
  git_historia: "Pozerám históriu zmien",
  git_zmena: "Pozerám zmenu",
  zaznam_agenta: "Rozoberám kroky Staviteľa",
  kontajnery: "Pozerám kontajnery projektu",
  logy: "Čítam log",
  ci: "Pozerám zostavenie (CI)",
  znalostna_baza: "Hľadám v Znalostnej báze",
  znalostna_baza_dokument: "Čítam dokument zo Znalostnej bázy",
  databaza_uat: "Pýtam sa databázy UAT",
  plane_tiket: "Čítam tiket v Plane",
  rad: "Čakám v rade",
  // DEV-356: the answer went back to its agent — a passed-on block was not Slovak.
  jazyk: "Prepisujem po slovensky",
  // DEV-511: the brief's list of documents from the internet went back to be completed.
  podklady: "Dopĺňam",
  // DEV-930: the turn carries Dedo's answer to a question asked in another conversation about the project.
  odpoved_deda: "Pokračujem s odpoveďou Deda",
};

export function stepLabel(tool: string, target: string): string {
  const verb = STEP_VERBS[tool] ?? tool;
  return target ? `${verb} — ${target}` : verb;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return "";
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  const rest = s % 60;
  return rest ? `${m} min ${rest} s` : `${m} min`;
}

/** Cost of the answer by the same price list as Costs (ICCINT-168). Without it the model price list or the rate is not
 *  yet known, or it is an old answer without a session log — never „nezadaná cena". */
export function formatCost(eur: number | null | undefined): string {
  if (eur == null) return "cena sa zatiaľ nedá vyčísliť";
  return `${eur.toLocaleString("sk-SK", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
}

// The „what we are talking about" choice — a version with the phase and build state.
const STAGE_LABELS: Record<string, string> = {
  priprava: "príprava",
  navrh: "návrh",
  vizual: "vizuál",
  programovanie: "programovanie",
  verifikacia: "verifikácia",
  done: "hotová",
};
const STATUS_LABELS: Record<string, string> = {
  agent_working: "agent pracuje",
  awaiting_manazer: "čaká na Manažéra",
  blocked: "zastavená",
  paused: "pozastavená",
  done: "hotová",
};

export function versionOptionLabel(v: PoradcaVersionInfo): string {
  if (!v.stage) return `${v.version_number} — stavba nezačala`;
  const stage = STAGE_LABELS[v.stage] ?? v.stage;
  const status = v.status ? (STATUS_LABELS[v.status] ?? v.status) : "";
  return v.stage === "done" ? `${v.version_number} — hotová` : `${v.version_number} — ${stage}, ${status}`;
}
