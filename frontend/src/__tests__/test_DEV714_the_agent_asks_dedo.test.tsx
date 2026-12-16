/**
 * DEV-714 — an agent of the cockpit asks Dedo directly; the Manažér sees the question and Dedo's answer in the
 * conversation and copies nothing. 10.12.2026 the Director: „…ako projektant by mohol opýtať niečo do teba priamo a nie
 * takýmto spôsobom.“ — the batch: „Súhlasím“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";

const ideasApi = vi.hoisted(() => ({
  listIdeasApi: vi.fn(),
  createIdeaApi: vi.fn(),
  getIdeaApi: vi.fn(),
  throwAwayIdeaApi: vi.fn(),
  ideaAddedApi: vi.fn(),
  ideaFoundedApi: vi.fn(),
  ideaTicketApi: vi.fn(),
}));
const poradcaApi = vi.hoisted(() => ({
  askPoradcaApi: vi.fn(),
  getPoradcaStatusApi: vi.fn(),
  getPoradcaConversationApi: vi.fn(),
  buildPoradcaWsUrl: () => "ws://test",
  getPoradcaAttachmentApi: vi.fn(),
}));
vi.mock("@/services/api/ideas", () => ideasApi);
vi.mock("@/services/api/poradca", () => poradcaApi);
vi.mock("@/store/authStore", () => ({
  useAuthStore: (sel: (s: unknown) => unknown) => sel({ token: "t", user: { id: "me", username: "alex" } }),
}));
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (sel: (s: unknown) => unknown) => sel({ setSelectedProject: vi.fn() }),
}));

import IdeasPage from "@/pages/IdeasPage";
import DedoQuestionCard from "@/components/poradca/DedoQuestionCard";
import type { PoradcaMessage } from "@/types/poradca";

const QUESTION = "Na akej adrese beží Plane?";
const ANSWER = "Plane beží na https://plane.icc.sk.";
const MEASURED = "$ curl -s -o /dev/null -w '%{http_code}' https://plane.icc.sk/ → 200";
const NOW = Date.parse("2026-12-10T12:00:00Z");
const hoursAgo = (h: number, base = NOW) => new Date(base - h * 3_600_000).toISOString();

function dedoMessage(createdHoursAgo: number, answered = false, base = NOW): PoradcaMessage {
  return {
    held_for_answer: false,
    id: "m-dedo",
    author: "dedo",
    content: `Otázka pre Deda:\n${QUESTION}\n\nČaká na odpoveď.`,
    steps: [],
    attachments: [],
    status: "done",
    created_at: hoursAgo(createdHoursAgo, base),
    dedo_question: answered
      ? {
          question: QUESTION,
          answer: ANSWER,
          measured: MEASURED,
          answered_at: hoursAgo(0.5, base),
          dedo_listening: false,
        }
      : { question: QUESTION, answer: null, measured: null, answered_at: null, dedo_listening: false },
  };
}

describe("the question for Dedo in the conversation (DEV-714)", () => {
  it("waits with how long, without warning the Manažér", () => {
    render(<DedoQuestionCard message={dedoMessage(1)} agentName="Projektant" now={NOW} />);

    const card = screen.getByRole("region", { name: "Otázka pre Deda" });
    expect(card).toHaveAttribute("data-dedo-question", "waiting");
    expect(within(card).getByText("Projektant sa pýta Deda")).toBeInTheDocument();
    expect(within(card).getByText(QUESTION)).toBeInTheDocument();
    expect(within(card).getByText("Čaká na odpoveď Deda · pred 1 h")).toBeInTheDocument();
  });

  it("long unanswered, it tells the Manažér to decide whether to wait", () => {
    render(<DedoQuestionCard message={dedoMessage(5)} agentName="Projektant" now={NOW} />);

    const card = screen.getByRole("region", { name: "Otázka pre Deda" });
    expect(card).toHaveAttribute("data-dedo-question", "overdue");
    expect(card).toHaveTextContent(
      "Dedo neodpovedá už 5 h. Rozhodni, či na odpoveď počkáš, alebo pokračuješ bez nej.",
    );
  });

  it("answered, it shows the answer, how Dedo measured it, and that the agent gets it by itself", () => {
    render(<DedoQuestionCard message={dedoMessage(5, true)} agentName="Poradca" now={NOW} />);

    const card = screen.getByRole("region", { name: "Otázka pre Deda" });
    expect(card).toHaveAttribute("data-dedo-question", "answered");
    expect(within(card).getByText("Odpoveď Deda · pred 30 min")).toBeInTheDocument();
    expect(within(card).getByText(ANSWER)).toBeInTheDocument();
    expect(within(card).getByText(MEASURED)).toBeInTheDocument();
    expect(card).toHaveTextContent("Poradca odpoveď dostane na začiatku svojho ďalšieho ťahu — nič nekopíruj.");
    expect(card).not.toHaveTextContent("Dedo neodpovedá");
  });
});

describe("the Projektant's conversation (DEV-714)", () => {
  const sockets: { onmessage?: (m: { data: string }) => void }[] = [];

  beforeEach(() => {
    Object.values(ideasApi).forEach((f) => f.mockReset());
    sockets.length = 0;
    poradcaApi.getPoradcaStatusApi.mockResolvedValue({
      ready: true,
      problems: [],
      running: 0,
      max_concurrent: 3,
      attachments_max_count: 0,
    });
    vi.stubGlobal(
      "WebSocket",
      class {
        onmessage?: (m: { data: string }) => void;
        constructor() {
          sockets.push(this);
        }
        close() {}
      },
    );
  });

  it("draws the question as Dedo's card and reloads the conversation when Dedo answers", async () => {
    const idea = {
      id: "i1",
      title: "NEX Team Calendar",
      state: "open",
      conversation_id: "c1",
      author_name: "Alex",
      running: false,
      cost: 0,
      created_at: hoursAgo(2),
      updated_at: hoursAgo(1),
    };
    ideasApi.listIdeasApi.mockResolvedValue([idea]);
    ideasApi.getIdeaApi.mockResolvedValue(idea);
    poradcaApi.getPoradcaConversationApi
      .mockResolvedValueOnce({ id: "c1", messages: [dedoMessage(1, false, Date.now())] })
      .mockResolvedValue({ id: "c1", messages: [dedoMessage(1, true, Date.now())] });

    render(
      <MemoryRouter initialEntries={["/projektant/i1"]}>
        <Routes>
          <Route path="/projektant/:ideaId" element={<IdeasPage />} />
        </Routes>
      </MemoryRouter>,
    );

    const card = await screen.findByRole("region", { name: "Otázka pre Deda" });
    expect(within(card).getByText("Projektant sa pýta Deda")).toBeInTheDocument();
    expect(card).toHaveAttribute("data-dedo-question", "waiting");

    await waitFor(() => expect(sockets.some((s) => s.onmessage)).toBe(true));
    act(() => {
      sockets.forEach((s) => s.onmessage?.({ data: JSON.stringify({ type: "dedo_answered", message_id: "m-dedo" }) }));
    });

    await waitFor(() =>
      expect(screen.getByRole("region", { name: "Otázka pre Deda" })).toHaveAttribute("data-dedo-question", "answered"),
    );
    expect(screen.getByText(ANSWER)).toBeInTheDocument();
  });
});
