// Poradca (ICCINT-167) — conversations with a read-and-advise-only agent. Backend: `backend/api/routes/poradca.py`.
// gets here via `npm run codegen` and the type-check catches it.

import type { components } from "@/services/api/pipeline.generated";

type S = components["schemas"];

export type PoradcaMessage = S["PoradcaMessageRead"];
/** DEV-513 — „Stiahnuť do projektu“: whether the download started and how many documents the answer offers. */
export type PoradcaReferencesStarted = S["PoradcaReferencesStarted"];
export type PoradcaConversation = S["PoradcaConversationRead"];
export type PoradcaConversationDetail = S["PoradcaConversationDetail"];
export type PoradcaStatus = S["PoradcaStatus"];
export type PoradcaProjectContext = S["PoradcaProjectContext"];
export type PoradcaVersionInfo = S["PoradcaVersionInfo"];
/** DEV-138 — the conversation for the cards of a version in its current phase; `null` = the card founds one. */
export type PoradcaReviewConversation = S["PoradcaReviewConversation"];
/** DEV-83 — a choice Poradca marked in its answer, checked against the card it names. */
export type PoradcaChoice = S["PoradcaChoiceRead"];
/** DEV-119 — the ticket Poradca proposes and the preview „Založiť tiket" opens with. */
export type PoradcaTicketDraft = S["PoradcaTicketDraft"];
export type PoradcaTicketCreate = S["PoradcaTicketCreate"];
export type PoradcaTicketFounded = S["PoradcaTicketFounded"];
/** DEV-218 — the tickets „Priložiť k odpovedi agentovi" attached from Plane and the lines for the answer. */
export type PoradcaAgentTicketsAttached = S["PoradcaAgentTicketsAttached"];

/** Live progress event — tool and target, never content. */
export type PoradcaEvent =
  | { type: "step"; message_id: string; tool: string; target: string }
  | { type: "queued"; message_id: string; limit: number }
  | { type: "finished"; message_id: string; status: string }
  // DEV-714: Dedo answered the agent's question — the conversation shows the answer.
  | { type: "dedo_answered"; message_id: string }
  // DEV-767: Dedo got the agent's question (his bell, or his queue) — the card says so.
  | { type: "dedo_seen"; message_id: string }
  | { type: "deleted" };

/** DEV-318 — Nápady: a new idea talked over with Poradca before any project exists, and where it ended. */
export type Idea = S["IdeaRead"];
export type IdeaDetail = S["IdeaDetail"];
export type IdeaOutcome = S["IdeaOutcome"];
/** DEV-318 — a new project's brief in an answer: it prefills the form Nový projekt. */
export type IdeaProjectBrief = S["IdeaProjectBriefRead"];
