// DEV-542 — the admin account moves an idea, with its talk with Poradca, to another account. Apart from the ideas
// client: the move asks for it whatever the page mocks.
import type { components } from "@/services/api/pipeline.generated";
import api from "../api";

export type IdeaMove = components["schemas"]["IdeaMoveRead"];

export function moveIdeaApi(ideaId: string, userId: string): Promise<components["schemas"]["IdeaDetail"]> {
  return api.post(`/poradca/ideas/${ideaId}/move`, { user_id: userId });
}
