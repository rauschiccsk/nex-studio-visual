/**
 * DEV-539 — the UAT test with Sprievodca and Poradca: the guide one change at a time, „Funguje“ moves on, „Nefunguje“
 * records what happened and asks Poradca with the whole context, the summary leads to „Akceptovať“ or the fix.
 * Director 28.11.2026: „Najviac ocením interaktívnú práciu práve pri UAT testovaní … chýba interaktívna komunikácia.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import "@testing-library/jest-dom/vitest";

const { deploy, poradca } = vi.hoisted(() => ({
  deploy: { getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() },
  poradca: { askPoradcaApi: vi.fn(), createPoradcaConversationApi: vi.fn(), getPoradcaStatusApi: vi.fn() },
}));
vi.mock("@/services/api/deploy", () => deploy);
vi.mock("@/services/api/poradca", () => poradca);
vi.mock("@/hooks/usePoradcaConversation", () => ({
  usePoradcaConversation: () => {
    const [detail, setDetail] = useState<unknown>(null);
    return { detail, setDetail, error: null, reload: vi.fn() };
  },
}));
vi.mock("@/components/poradca/PoradcaAnswer", () => ({
  default: ({ message }: { message: { content: string } }) => <p>Poradca: {message.content}</p>,
}));
vi.mock("@/components/poradca/PoradcaComposer", () => ({ default: () => <div>pole Poradcu</div> }));

import UatWalkthrough, { UatWalkthroughSection } from "@/components/deploy/UatWalkthrough";
import { clarityQuestion, testContext } from "@/lib/uatTesting";
import type { DeployMatrixRow } from "@/types/deploy";

const SECTIONS = [
  { title: "Nová oblasť", screen: "Oblasti", data: null, steps: ["Klikni Nová oblasť.", "Ulož."], expected: ["Oblasť je v zozname."] },
  { title: "Export do PDF", screen: "Vedomosť", data: "Reklamácie", steps: ["Klikni Export."], expected: ["PDF má text aj prílohy."] },
];
const ROW = { customer_id: "c1", customer_name: "ICC", uat_version: "1.3.0", uat_url: "https://uat-icc-knowledge.isnex.eu" } as DeployMatrixRow;

function progress(checks: { item: string; status: string; note?: string | null; clear?: boolean | null }[]) {
  return { checks, total: SECTIONS.length, tested: 0, untested: [], broken: [] };
}

beforeEach(() => {
  for (const fn of [...Object.values(deploy), ...Object.values(poradca)]) fn.mockReset();
  window.sessionStorage.clear();
  deploy.getUatGuide.mockResolvedValue({ source: "guide", sections: SECTIONS, addresses: [], logins: [] });
  poradca.getPoradcaStatusApi.mockResolvedValue({ ready: true, problems: [] });
});

describe("the context Poradca is told", () => {
  it("names the version, the customer, the change, its steps and what has to happen, and asks for a verdict", () => {
    const text = testContext("1.3.0", "ICC", SECTIONS[1]!);
    expect(text).toContain("Skúšam v UAT verziu 1.3.0 u zákazníka ICC. Zmena: „Export do PDF“.");
    expect(text).toContain("Obrazovka: Vedomosť.");
    expect(text).toContain("Údaje: Reklamácie.");
    expect(text).toContain("Kroky:\n1. Klikni Export.");
    expect(text).toContain("Očakávané: PDF má text aj prílohy.");
    expect(text).toMatch(/chyba aplikácie, nejasný návod alebo očakávané správanie/);
  });
});

describe("the walkthrough", () => {
  it("one change at a time — „Funguje“ asks whether it was clear, and „Áno“ moves on (DEV-550)", async () => {
    deploy.getUatChecks.mockResolvedValue(progress([]));
    deploy.setUatCheck.mockResolvedValue(progress([{ item: "Nová oblasť", status: "tested", clear: true }]));
    render(<UatWalkthrough appName="NEX Inbox" byTicket={false} slug="nex-knowledge" row={ROW} version="1.3.0" onAccept={vi.fn()} />);

    expect(await screen.findByText("Zmena 1 z 2")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Nová oblasť" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Otvoriť NEX Inbox v UAT/ })).toHaveAttribute("href", ROW.uat_url);
    fireEvent.click(screen.getByRole("button", { name: "Funguje" }));
    const question = screen.getByRole("group", { name: "Bolo to pre teba jasné?" });
    expect(deploy.setUatCheck).not.toHaveBeenCalled();
    fireEvent.click(within(question).getByRole("button", { name: "Áno, bolo to jasné" }));

    expect(await screen.findByText("Zmena 2 z 2")).toBeInTheDocument();
    expect(deploy.setUatCheck).toHaveBeenCalledWith("c1", {
      version_number: "1.3.0",
      item: "Nová oblasť",
      status: "tested",
      note: null,
      clear: true,
    });
    expect(screen.queryByRole("group", { name: "Bolo to pre teba jasné?" })).toBeNull();
  });

  it("„Nie celkom“ records what was unclear and asks Poradca how to make it clearer (DEV-550)", async () => {
    deploy.getUatChecks.mockResolvedValue(progress([]));
    deploy.setUatCheck.mockResolvedValue(
      progress([{ item: "Nová oblasť", status: "tested", note: "Nevedel som, kde je Uložiť.", clear: false }]),
    );
    poradca.createPoradcaConversationApi.mockResolvedValue({
      id: "conv2",
      messages: [
        { id: "m1", author: "human", content: "…" },
        { id: "m2", author: "poradca", content: "Tlačidlo Uložiť dajme hore — navrhujem tiket." },
      ],
    });
    render(<UatWalkthrough appName="NEX Inbox" byTicket={false} slug="nex-knowledge" row={ROW} version="1.3.0" onAccept={vi.fn()} />);

    fireEvent.click(await screen.findByRole("button", { name: "Funguje" }));
    fireEvent.click(screen.getByRole("button", { name: "Nie celkom" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Čo nebolo jasné" }), {
      target: { value: "Nevedel som, kde je Uložiť." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Zapísať a spýtať sa Poradcu" }));

    expect(await screen.findByText("Poradca: Tlačidlo Uložiť dajme hore — navrhujem tiket.")).toBeInTheDocument();
    expect(deploy.setUatCheck).toHaveBeenCalledWith("c1", {
      version_number: "1.3.0",
      item: "Nová oblasť",
      status: "tested",
      note: "Nevedel som, kde je Uložiť.",
      clear: false,
    });
    const [, question] = poradca.createPoradcaConversationApi.mock.calls[0]!;
    expect(question).toBe(clarityQuestion("1.3.0", "ICC", SECTIONS[0]!, "Nevedel som, kde je Uložiť."));
    expect(question).toContain("Zmena funguje, ale nebolo mi jasné: Nevedel som, kde je Uložiť.");
    expect(question).toMatch(/navrhni tiket projektu\.$/);
  });

  it("„Nefunguje“ records what happened and asks Poradca with the whole context", async () => {
    deploy.getUatChecks.mockResolvedValue(progress([{ item: "Nová oblasť", status: "tested" }]));
    deploy.setUatCheck.mockResolvedValue(
      progress([{ item: "Nová oblasť", status: "tested" }, { item: "Export do PDF", status: "broken", note: "PDF je prázdne." }]),
    );
    poradca.createPoradcaConversationApi.mockResolvedValue({
      id: "conv1",
      messages: [
        { id: "m1", author: "human", content: "…" },
        { id: "m2", author: "poradca", content: "Je to chyba aplikácie — navrhujem tiket." },
      ],
    });
    render(<UatWalkthrough appName="NEX Inbox" byTicket={false} slug="nex-knowledge" row={ROW} version="1.3.0" onAccept={vi.fn()} />);

    fireEvent.click(await screen.findByRole("button", { name: "Nefunguje" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Čo sa stalo" }), { target: { value: "PDF je prázdne." } });
    fireEvent.click(screen.getByRole("button", { name: "Zapísať a spýtať sa Poradcu" }));

    expect(await screen.findByText("Poradca: Je to chyba aplikácie — navrhujem tiket.")).toBeInTheDocument();
    expect(deploy.setUatCheck).toHaveBeenCalledWith("c1", {
      version_number: "1.3.0",
      item: "Export do PDF",
      status: "broken",
      note: "PDF je prázdne.",
      clear: null,
    });
    const [slug, question, versionId] = poradca.createPoradcaConversationApi.mock.calls[0]!;
    expect([slug, versionId]).toEqual(["nex-knowledge", null]);
    expect(question).toContain("Zmena: „Export do PDF“.");
    expect(question).toMatch(/Čo vidím: PDF je prázdne\.$/);
    expect(window.sessionStorage.getItem("nex-uat-talk:nex-knowledge:1.3.0:c1")).toBe("conv1");
  });

  it("everything works — the summary offers Akceptovať", async () => {
    deploy.getUatChecks.mockResolvedValue(progress(SECTIONS.map((s) => ({ item: s.title, status: "tested" }))));
    const accept = vi.fn();
    render(<UatWalkthrough appName="NEX Inbox" byTicket={false} slug="nex-knowledge" row={ROW} version="1.3.0" onAccept={accept} />);

    const summary = await screen.findByRole("status");
    expect(summary).toHaveTextContent("Funguje: 2 · Nefunguje: 0 · Nebolo jasné: 0 · Spolu: 2");
    fireEvent.click(within(summary).getByRole("button", { name: "Všetko funguje — Akceptovať" }));
    expect(accept).toHaveBeenCalledWith(ROW);
  });

  it("what worked but was not clear is named in the summary, and Akceptovať stays (DEV-550)", async () => {
    deploy.getUatChecks.mockResolvedValue(
      progress([
        { item: "Nová oblasť", status: "tested", clear: true },
        { item: "Export do PDF", status: "tested", clear: false, note: "Nevedel som, kde je Export." },
      ]),
    );
    render(<UatWalkthrough appName="NEX Inbox" byTicket={false} slug="nex-knowledge" row={ROW} version="1.3.0" onAccept={vi.fn()} />);

    const summary = await screen.findByRole("status");
    expect(summary).toHaveTextContent("Funguje: 2 · Nefunguje: 0 · Nebolo jasné: 1 · Spolu: 2");
    expect(summary).toHaveTextContent("Nebolo jasné: Export do PDF. Návrhy Poradcu, ako to sprehľadniť, sú v Plane");
    expect(within(summary).getByRole("button", { name: "Všetko funguje — Akceptovať" })).toBeInTheDocument();
  });

  it("something does not work — the summary names it and leads to the fix, not to Akceptovať", async () => {
    deploy.getUatChecks.mockResolvedValue(
      progress([{ item: "Nová oblasť", status: "tested" }, { item: "Export do PDF", status: "broken" }]),
    );
    render(<UatWalkthrough appName="NEX Inbox" byTicket={false} slug="nex-knowledge" row={ROW} version="1.3.0" onAccept={vi.fn()} />);

    const summary = await screen.findByRole("status");
    expect(summary).toHaveTextContent("Nefunguje: Export do PDF.");
    expect(within(summary).queryByRole("button")).toBeNull();
  });
});

describe("the section on the UAT tab", () => {
  it("offers the walkthrough of the customer running a version on UAT, and opens it", async () => {
    deploy.getUatChecks.mockResolvedValue(progress([]));
    const rows = [{ ...ROW, uat_version: null, customer_id: "c0", customer_name: "Nikto" }, ROW] as DeployMatrixRow[];
    render(<UatWalkthroughSection appName="NEX Inbox" byTicket={false} slug="nex-knowledge" rows={rows} onAccept={vi.fn()} onProd={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Skúšať so Sprievodcom — 1.3.0 u ICC" }));

    await waitFor(() => expect(deploy.getUatChecks).toHaveBeenCalledWith("c1", "1.3.0"));
    expect(await screen.findByText("Zmena 1 z 2")).toBeInTheDocument();
  });
});
