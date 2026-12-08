/**
 * DEV-553, DEV-554 — the dialog of the Staviteľ and Poradca stands right in the conversation of Riadiace centrum, where it
 * happened, and grows as it happens: each step in a sentence for the Manažér, its technical text folded.
 * Director 29.11.2026: „Chcel by som aby ten dialóg bol zobrazený v hlavnom okne a priebežne. Aby nebolo potrebné
 * niekde klikať inde. … Text má byť výstižný ludsky.“
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

vi.mock("@/services/api/agreement", () => ({ getAgreementDialogApi: vi.fn() }));

import ConversationThread from "@/components/controlCenter/ConversationThread";
import { useAgreementDialog } from "@/hooks/useAgreementDialog";
import { getAgreementDialogApi, type AgreementTopic } from "@/services/api/agreement";

const api = { getAgreementDialogApi: vi.mocked(getAgreementDialogApi) };
import type { PipelineMessage } from "@/services/api/pipeline";

function message(seq: number, over: Partial<PipelineMessage> = {}): PipelineMessage {
  return {
    id: `m${seq}`,
    version_id: "v1",
    stage: "verifikacia",
    author: "system",
    recipient: "manazer",
    kind: "notification",
    content: `Správa ${seq}.`,
    status: "delivered",
    payload: null,
    created_at: "2026-11-29T20:00:00Z",
    seq,
    ...over,
  } as PipelineMessage;
}

const TOPIC = {
  kind: "cards",
  stage: "programovanie",
  title: "Verifikácia našla blokujúcu chybu. Ako chceš pokračovať?",
  status: "agreed",
  result: "Dohodli sa — pokračuje sa podľa návrhu Poradcu.",
  seq: 2,
  rounds: [
    {
      round: 1,
      builder: "Verifikácia našla chybu. Navrhujem: Spustiť pripravenú opravu.",
      builder_detail: "Karta 1: Verifikácia našla blokujúcu chybu. Ako chceš pokračovať? — navrhujem: Spustiť pripravenú opravu",
      poradca: "Súhlasím. Sprievodca je pri veľkom objeme pomalý; oprava ho zrýchli bez zmeny databázy.",
      poradca_detail: "Karta 1:\nvoľba: Spustiť pripravenú opravu\nprečo: `WORK_LAST` v state.py:85-97 …",
      outcome: "agreed",
      reason: null,
    },
  ],
} as unknown as AgreementTopic;

// What the dialog already shows: Poradca's round in the conversation, his decided card, his fix brief, the notice.
const SHOWN_BY_THE_DIALOG = [
  message(3, { author: "poradca", recipient: "ai_agent", content: "Poradca v dohode … <posudok>", payload: { agreement: { kind: "cards" } } }),
  message(4, { author: "poradca", recipient: "ai_agent", kind: "answer", content: "→ návrh Poradcu", payload: { consultation_decision: { via: "agreement" } } }),
  message(5, { author: "poradca", recipient: "ai_agent", kind: "return", content: "Bod 2 nehovorí…", payload: { manazer_fix_directive: true } }),
  message(6, { content: "Toto rozhoduje len Manažér…", payload: { agreement: { kind: "cards", outcome: "manazer" } } }),
];

function thread(messages: PipelineMessage[], topics: AgreementTopic[] | null) {
  return render(<ConversationThread messages={messages} activity={[]} working={false} topics={topics} />);
}

beforeEach(() => {
  // braces: a hook that returns the stand-in would have vitest call it after the test as its teardown
  api.getAgreementDialogApi.mockReset();
});
afterEach(() => vi.useRealTimers());

describe("the dialog in the conversation", () => {
  it("stands right after the message its last round answers, without anything to open", () => {
    thread([message(1), message(2, { content: "Verifikácia našla chybu." }), message(7, { content: "Oprava beží." })], [TOPIC]);

    const items = screen.getAllByRole("listitem").map((li) => li.textContent ?? "");
    expect(items.findIndex((t) => t.includes("Verifikácia našla chybu."))).toBe(1);
    expect(items[2]).toContain("Dohoda Staviteľa a Poradcu");
    expect(items[3]).toContain("Oprava beží.");
    expect(screen.queryByRole("button", { name: /Celý dialóg/ })).toBeNull();
  });

  it("says each step in human words in its colour, the technical text folded under Podrobnosti", () => {
    thread([message(2)], [TOPIC]);
    const topic = screen.getByTestId("agreement-topic");

    expect(topic.querySelector('[data-tone="stavitel"]')).toHaveTextContent("Staviteľ: Verifikácia našla chybu. Navrhujem: Spustiť pripravenú opravu.");
    const poradca = topic.querySelector('[data-tone="poradca"]') as HTMLElement;
    expect(poradca).toHaveTextContent("Poradca: Súhlasím. Sprievodca je pri veľkom objeme pomalý");
    const details = within(poradca).getByText("Podrobnosti").closest("details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(details).toHaveTextContent("state.py:85-97");
    expect(topic.querySelector('[data-tone="agreed"]')).toHaveTextContent("Dohodli sa — pokračuje sa podľa návrhu Poradcu.");
    expect(topic).toHaveTextContent("1 kolo · dohodnuté");
  });

  // DEV-685 — the Director, 08.12.2026, beside Riadiace centrum after 5.28.1: „Poradca z modrej farby sa stal zelený prosím
  // dať tam modrú farbu.“ Poradca is the blue of category 6 in every theme — his row in the dialog and his bubble.
  it("⚠️ Poradca is blue — his row of the dialog and his bubble in the conversation, the Staviteľ amber", () => {
    thread([message(2), message(9, { author: "poradca", content: "Odpoveď Poradcu." })], [TOPIC]);
    const topic = screen.getByTestId("agreement-topic");

    const row = topic.querySelector('[data-tone="poradca"]') as HTMLElement;
    expect(row.className).toContain("bg-[var(--color-category-6-solid)]/10");
    expect((topic.querySelector('[data-tone="stavitel"]') as HTMLElement).className).toContain("var(--color-category-1-solid)");
    const bubble = screen.getByText("Odpoveď Poradcu.").closest("div.rounded-lg") as HTMLElement;
    expect(bubble.className).toContain("bg-[var(--color-category-6-solid)]/10");
  });

  it("draws Poradca's raw words of the agreement once — in the topic, not again as bubbles", () => {
    thread([message(2), ...SHOWN_BY_THE_DIALOG], [TOPIC]);

    expect(screen.queryByText(/<posudok>/)).toBeNull();
    expect(screen.queryByText("Bod 2 nehovorí…")).toBeNull();
    expect(screen.queryByText("Toto rozhoduje len Manažér…")).toBeNull();
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
  });

  it("without the dialog the conversation keeps those words", () => {
    thread([message(2), ...SHOWN_BY_THE_DIALOG], null);

    expect(screen.getByText("Bod 2 nehovorí…")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
  });

  it("while Poradca answers, the topic says so and has no end yet; a phase topic is named", () => {
    const asking = {
      ...TOPIC,
      kind: "spec",
      title: "Špecifikácia",
      status: "poradca",
      result: null,
      rounds: [{ ...TOPIC.rounds[0]!, builder: "Špecifikácia je hotová — posúď ju, prosím.", poradca: "", poradca_detail: "", outcome: "asking" }],
    } as unknown as AgreementTopic;
    thread([message(2)], [asking]);
    const topic = screen.getByTestId("agreement-topic");

    expect(topic).toHaveTextContent("Dohoda Staviteľa a Poradcu — Špecifikácia");
    expect(topic.querySelector('[data-tone="poradca"]')).toHaveTextContent("Poradca: premýšľa nad odpoveďou…");
    expect(topic.querySelector('[data-tone="agreed"]')).toBeNull();
  });
});

describe("the dialog is kept current", () => {
  it("is read again while Poradca answers, and once he answered no more", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.getAgreementDialogApi
      .mockResolvedValueOnce([{ ...TOPIC, status: "poradca" }])
      .mockResolvedValue([TOPIC]);
    const { result } = renderHook(() => useAgreementDialog("v1", 1));
    await waitFor(() => expect(result.current?.[0]?.status).toBe("poradca"));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    await waitFor(() => expect(result.current?.[0]?.status).toBe("agreed"));
    const calls = api.getAgreementDialogApi.mock.calls.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(9000);
    });

    expect(api.getAgreementDialogApi.mock.calls.length).toBe(calls);
  });

  it("a dialog that cannot be read leaves the conversation as it is", async () => {
    api.getAgreementDialogApi.mockRejectedValue(new Error("down"));
    const { result } = renderHook(() => useAgreementDialog("v1", 1));

    await waitFor(() => expect(api.getAgreementDialogApi).toHaveBeenCalled());
    await act(async () => undefined);
    expect(result.current).toBeNull();
  });
});
