// DEV-716 — the board of Projekty: every project the person sees as a card in the column of its real state.
import { api } from "@/services/api";
import type { components } from "@/services/api/pipeline.generated";

export type BoardCard = components["schemas"]["BoardCard"];
export type BoardInstallation = components["schemas"]["BoardInstallation"];
export type BoardColumn = BoardCard["column"];

export function getProjectBoardApi(): Promise<BoardCard[]> {
  return api.get<BoardCard[]>("/projects/board");
}
