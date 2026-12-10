// DEV-716 — the board of Projekty: every project the person sees as a card in the column of its real state.
import { api } from "@/services/api";
import type { components } from "@/services/api/pipeline.generated";

type BoardCardRead = components["schemas"]["BoardCard"];
export type BoardExtras = components["schemas"]["BoardExtras"];
/** A card as the page draws it: the board's answer, and what GitHub and Plane add once they answer (DEV-724). */
export type BoardCard = BoardCardRead & Partial<Pick<BoardExtras, "kit_latest" | "tickets">>;
export type BoardInstallation = components["schemas"]["BoardInstallation"];
export type BoardColumn = BoardCard["column"];

export function getProjectBoardApi(): Promise<BoardCard[]> {
  return api.get<BoardCardRead[]>("/projects/board");
}

/** DEV-724 — the newest template and the open tickets of the cards, asked after the board is on the screen. */
export function getProjectBoardExtrasApi(): Promise<BoardExtras[]> {
  return api.get<BoardExtras[]>("/projects/board/extras");
}
