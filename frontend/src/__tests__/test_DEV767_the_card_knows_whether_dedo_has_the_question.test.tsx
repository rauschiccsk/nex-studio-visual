/**
 * DEV-767 — the bell: Dedo hears an agent's question the moment it is asked, and the Manažér's card says whether Dedo
 * has it. 15.12.2026 the Director, on a watcher that would look for questions every few minutes: „Toto sa mi nepáči,
 * budú dni, keď vôbec nebude žiadná taká otázka, a práca strážcu bude úplbe zbytočná.“ — on the bell: „Súhlasím,
 * založ tikety a urob zvonček“ (16.12.2026).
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
  continueWithDedoApi: vi.fn(),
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
const NOW = Date.parse("2026-12-16T10:00:00Z");
const minutesAgo = (m: number, base = NOW) => new Date(base - m * 60_000).toISOString();
const AWAY = "Dedo teraz nepočúva — otázku uvidí, len čo sa pripojí (ak nebeží, pri najbližšom spustení).";

interface Waiting {
  seenMinutesAgo?: number;
  listening?: boolean;
  askedMinutesAgo?: number;
}

function waiting({ seenMinutesAgo, listening = false, askedMinutesAgo = 20 }: Waiting, base = NOW): PoradcaMessage {
  return {
    held_for_answer: false,
    id: "m-dedo",
    author: "dedo",
    content: `Otázka pre Deda:\n${QUESTION}\n\nČaká na odpoveď.`,
    steps: [],
    attachments: [],
    status: "done",
    created_at: minutesAgo(askedMinutesAgo, base),
    dedo_question: {
      question: QUESTION,
      answer: null,
      measured: null,
      answered_at: null,
      seen_by_dedo_at: seenMinutesAgo === undefined ? null : minutesAgo(seenMinutesAgo, base),
      dedo_listening: listening,
    },
  };
}

describe("the waiting question for Dedo says whether Dedo has it (DEV-767)", () => {
  it("Dedo has it: since when, and the answer comes by itself", () => {
    render(
      <DedoQuestionCard message={waiting({ seenMinutesAgo: 10, listening: true })} agentName="Projektant" now={NOW} />,
    );

    const card = screen.getByRole("region", { name: "Otázka pre Deda" });
    expect(within(card).getByText("Čaká na odpoveď Deda · pred 20 min")).toBeInTheDocument();
    expect(within(card).getByText("Dedo otázku dostal pred 10 min — odpoveď sa tu objaví sama.")).toBeInTheDocument();
  });

  it("Dedo listens but does not have it yet: it is on its way", () => {
    render(<DedoQuestionCard message={waiting({ listening: true })} agentName="Projektant" now={NOW} />);

    const card = screen.getByRole("region", { name: "Otázka pre Deda" });
    expect(within(card).getByText("Otázka práve ide Dedovi.")).toBeInTheDocument();
    expect(card).not.toHaveTextContent("nepočúva");
  });

  it("Dedo does not listen: he sees it once he connects, or at his next start", () => {
    render(<DedoQuestionCard message={waiting({})} agentName="Poradca" now={NOW} />);

    const card = screen.getByRole("region", { name: "Otázka pre Deda" });
    expect(within(card).getByText(AWAY)).toBeInTheDocument();
    expect(card).not.toHaveTextContent("Dedo otázku dostal");
  });

  it("long unanswered, it still says whether Dedo has it", () => {
    render(<DedoQuestionCard message={waiting({ askedMinutesAgo: 300 })} agentName="Poradca" now={NOW} />);

    const card = screen.getByRole("region", { name: "Otázka pre Deda" });
    expect(card).toHaveAttribute("data-dedo-question", "overdue");
    expect(within(card).getByText(AWAY)).toBeInTheDocument();
  });
});

describe("the Projektant's conversation (DEV-767)", () => {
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

  it("the card changes by itself when Dedo gets the question", async () => {
    const idea = {
      id: "i1",
      title: "Shopping Assistant",
      state: "open",
      conversation_id: "c1",
      author_name: "Alex",
      running: false,
      cost: 0,
      created_at: minutesAgo(60, Date.now()),
      updated_at: minutesAgo(30, Date.now()),
    };
    ideasApi.listIdeasApi.mockResolvedValue([idea]);
    ideasApi.getIdeaApi.mockResolvedValue(idea);
    poradcaApi.getPoradcaConversationApi
      .mockResolvedValueOnce({ id: "c1", messages: [waiting({}, Date.now())] })
      .mockResolvedValue({ id: "c1", messages: [waiting({ seenMinutesAgo: 0, listening: true }, Date.now())] });

    render(
      <MemoryRouter initialEntries={["/projektant/i1"]}>
        <Routes>
          <Route path="/projektant/:ideaId" element={<IdeasPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByText(AWAY)).toBeInTheDocument();
    await waitFor(() => expect(sockets.some((s) => s.onmessage)).toBe(true));
    act(() => {
      sockets.forEach((s) => s.onmessage?.({ data: JSON.stringify({ type: "dedo_seen", message_id: "m-dedo" }) }));
    });

    expect(await screen.findByText("Dedo otázku dostal pred chvíľou — odpoveď sa tu objaví sama.")).toBeInTheDocument();
  });
});
