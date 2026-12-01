/**
 * DEV-571 — „Založiť tiket“ under a Poradca answer that names another project of the cockpit: the preview says the
 * ticket goes to that project and that the build will wait on it.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { poradca } = vi.hoisted(() => ({
  poradca: { getPoradcaTicketDraftApi: vi.fn(), foundPoradcaTicketApi: vi.fn() },
}));
vi.mock("@/services/api/poradca", () => poradca);

import PoradcaTicketPanel from "@/components/poradca/PoradcaTicketPanel";

const WILL_WAIT = "Stavba NEX Finance 0.1.0 bude čakať, kým bude verzia projektu NEX DualBook s týmto tiketom hotová.";
const DRAFT = {
  kind: "project",
  title: "Popis rozhrania pre NEX Finance: /stock-value",
  description: "Doplniť mená polí.",
  ticket_type: "Task",
  work_kind: "change",
  way: "fast_fix",
  responsible_options: ["Zoltán"],
  responsible: "Zoltán",
  context: [WILL_WAIT],
  similar: [],
  plane_identifier: null,
  plane_url: null,
  target_project: "NEX DualBook",
};

beforeEach(() => {
  poradca.getPoradcaTicketDraftApi.mockReset();
});

describe("the preview of a ticket for another project", () => {
  it("says the ticket goes to that project and the build will wait on it", async () => {
    poradca.getPoradcaTicketDraftApi.mockResolvedValue(DRAFT);
    render(<PoradcaTicketPanel messageId="m1" onFounded={vi.fn()} onClose={vi.fn()} />);

    expect(
      await screen.findByText(
        "Tiket vznikne v module projektu NEX DualBook v evidencii DEV — v projekte, na ktorom táto stavba stojí. Je " +
          "to návrh — verziu ani rýchlu opravu nezakladá, o tom rozhoduješ ty v projekte NEX DualBook.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(WILL_WAIT)).toBeInTheDocument();
  });

  it("a ticket for the own project reads as before", async () => {
    poradca.getPoradcaTicketDraftApi.mockResolvedValue({ ...DRAFT, target_project: null, context: [] });
    render(<PoradcaTicketPanel messageId="m1" onFounded={vi.fn()} onClose={vi.fn()} />);

    expect(
      await screen.findByText(
        "Tiket vznikne v module projektu v evidencii DEV. Je to návrh — verziu ani rýchlu opravu nezakladá, o tom " +
          "rozhoduješ ty.",
      ),
    ).toBeInTheDocument();
  });
});
