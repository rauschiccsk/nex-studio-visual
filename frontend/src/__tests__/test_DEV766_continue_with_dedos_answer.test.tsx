/**
 * DEV-766 — once Dedo has answered, the Manažér lets the agent go on with one click. 15.12.2026 Dedo's answer stood in
 * the Projektant's conversation with only an empty field below it; the Director: „…tvoj odpoveď tam je ale nemám
 * žiadne tlačidlo ako pokračovať.“ — „Súhlasím, založ tiket a oprav kokpit“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join, relative, resolve } from "node:path";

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
const ANSWER = "Plane beží na https://plane.icc.sk.";
const CONTINUE = "Pokračovať s odpoveďou Deda";
const NOW = Date.parse("2026-12-15T20:00:00Z");

function answered(delivered = false, base = NOW): PoradcaMessage {
  const at = (h: number) => new Date(base - h * 3_600_000).toISOString();
  return {
    held_for_answer: false,
    id: "m-dedo",
    author: "dedo",
    content: `Otázka pre Deda:\n${QUESTION}`,
    steps: [],
    attachments: [],
    status: "done",
    created_at: at(1),
    dedo_question: {
      question: QUESTION,
      answer: ANSWER,
      measured: "$ curl … → 200",
      answered_at: at(0.5),
      delivered_at: delivered ? at(0.1) : null,
      dedo_listening: false,
    },
  };
}

describe("the answered question for Dedo (DEV-766)", () => {
  it("offers to go on with the answer while the agent has not had it", () => {
    const onContinue = vi.fn().mockResolvedValue(undefined);
    render(<DedoQuestionCard message={answered()} agentName="Projektant" now={NOW} onContinue={onContinue} />);

    const card = screen.getByRole("region", { name: "Otázka pre Deda" });
    fireEvent.click(within(card).getByRole("button", { name: CONTINUE }));

    expect(onContinue).toHaveBeenCalledTimes(1);
    expect(card).toHaveTextContent("Alebo mu napíš do poľa nižšie — odpoveď Deda dostane spolu s tvojou správou.");
    expect(card).not.toHaveTextContent("nič nekopíruj");
  });

  it("while the agent works, it offers nothing — the answer opens its next turn", () => {
    render(
      <DedoQuestionCard message={answered()} agentName="Poradca" now={NOW} running onContinue={vi.fn()} />,
    );

    const card = screen.getByRole("region", { name: "Otázka pre Deda" });
    expect(within(card).queryByRole("button", { name: CONTINUE })).not.toBeInTheDocument();
    expect(card).toHaveTextContent("Poradca odpoveď dostane na začiatku svojho ďalšieho ťahu — nič nekopíruj.");
  });

  it("once the agent has the answer, it says so and offers nothing", () => {
    render(<DedoQuestionCard message={answered(true)} agentName="Projektant" now={NOW} onContinue={vi.fn()} />);

    const card = screen.getByRole("region", { name: "Otázka pre Deda" });
    expect(within(card).queryByRole("button", { name: CONTINUE })).not.toBeInTheDocument();
    expect(card).toHaveTextContent("Projektant odpoveď dostal.");
  });

  it("a click that fails says why and can be tried again", async () => {
    const onContinue = vi.fn().mockRejectedValueOnce(new Error("boom")).mockResolvedValue(undefined);
    render(<DedoQuestionCard message={answered()} agentName="Projektant" now={NOW} onContinue={onContinue} />);

    const card = screen.getByRole("region", { name: "Otázka pre Deda" });
    fireEvent.click(within(card).getByRole("button", { name: CONTINUE }));

    expect(await within(card).findByText(/Pokračovať s odpoveďou Deda sa nepodarilo/)).toBeInTheDocument();
    await waitFor(() => expect(within(card).getByRole("button", { name: CONTINUE })).toBeEnabled());
  });
});

describe("the Projektant's conversation (DEV-766)", () => {
  beforeEach(() => {
    Object.values(ideasApi).forEach((f) => f.mockReset());
    poradcaApi.continueWithDedoApi.mockReset();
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
        close() {}
      },
    );
  });

  it("one click lets the Projektant go on with Dedo's answer", async () => {
    const idea = {
      id: "i1",
      title: "Shopping Assistant",
      state: "open",
      conversation_id: "c1",
      author_name: "Alex",
      running: false,
      cost: 0,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    ideasApi.listIdeasApi.mockResolvedValue([idea]);
    ideasApi.getIdeaApi.mockResolvedValue(idea);
    poradcaApi.getPoradcaConversationApi.mockResolvedValue({ id: "c1", messages: [answered(false, Date.now())] });
    poradcaApi.continueWithDedoApi.mockResolvedValue({
      id: "c1",
      messages: [
        answered(false, Date.now()),
        { ...answered(false, Date.now()), id: "m-h", author: "human", content: "Pokračuj s odpoveďou Deda.", dedo_question: null },
      ],
    });

    render(
      <MemoryRouter initialEntries={["/projektant/i1"]}>
        <Routes>
          <Route path="/projektant/:ideaId" element={<IdeasPage />} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.click(await screen.findByRole("button", { name: CONTINUE }));

    await waitFor(() => expect(poradcaApi.continueWithDedoApi).toHaveBeenCalledWith("c1"));
    expect(await screen.findByText("Pokračuj s odpoveďou Deda.")).toBeInTheDocument();
  });
});

describe("every conversation that shows Dedo's card lets the agent go on (DEV-766)", () => {
  const SRC = resolve(dirname(fileURLToPath(import.meta.url)), "..");

  function sources(dir: string): string[] {
    return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
      const path = join(dir, e.name);
      if (e.isDirectory()) return e.name === "__tests__" ? [] : sources(path);
      return /\.tsx$/.test(e.name) ? [path] : [];
    });
  }

  it("passes both the agent's running state and the continue action wherever the card is drawn", () => {
    const uses = sources(SRC).flatMap((file) =>
      [...readFileSync(file, "utf-8").matchAll(/<DedoQuestionCard\b[^>]*\/>/g)].map((m) => ({
        file: relative(SRC, file),
        tag: m[0],
      })),
    );

    expect(uses.length).toBeGreaterThan(0);
    expect(uses.filter((u) => !/\bonContinue=/.test(u.tag) || !/\brunning=/.test(u.tag))).toEqual([]);
  });
});
