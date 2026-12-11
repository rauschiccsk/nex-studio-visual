/**
 * DEV-690 — Sprievodca goes on past a change that cannot be tried now: one waiting for another app in the customer's
 * UAT, or one the Manažér postpones with why; the list says why, and the acceptance names both.
 * DEV-691 — the guide's `**…**` reads bold, not as stars.
 *
 * 09.12.2026 NEX Finance 0.2.0 on UAT MÁGERSTAV: Sprievodca stopped on its first change, which needs NEX DualBook 0.5.0
 * in the customer's UAT, and offered only „Funguje“ and „Nefunguje“; every step showed „kliknite **Načítať teraz**“.
 * Director: „Súhlasím, založ tikety a implementuj celý balík.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { useState } from "react";
import "@testing-library/jest-dom/vitest";

const { deploy, poradca } = vi.hoisted(() => ({
  deploy: { getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() },
  poradca: { askPoradcaApi: vi.fn(), createPoradcaConversationApi: vi.fn(), getPoradcaStatusApi: vi.fn() },
}));
vi.mock("@/services/api/deploy", () => deploy);
vi.mock("@/services/api/poradca", () => poradca);
vi.mock("@/services/api/planeTickets", () => ({ filePreparedTicketApi: vi.fn() }));
vi.mock("@/hooks/usePoradcaConversation", () => ({
  usePoradcaConversation: () => {
    const [detail, setDetail] = useState<unknown>(null);
    return { detail, setDetail, error: null, reload: vi.fn() };
  },
}));
vi.mock("@/components/poradca/PoradcaAnswer", () => ({ default: () => null }));
vi.mock("@/components/poradca/PoradcaComposer", () => ({ default: () => <div>pole Poradcu</div> }));

import UatWalkthrough from "@/components/deploy/UatWalkthrough";
import UatGuidePanel from "@/components/deploy/UatGuidePanel";
import { acceptanceTesting, combineProgress } from "@/lib/uatTesting";
import type { DeployMatrixRow, UatProgress } from "@/types/deploy";

const START = "Začiatok evidencie podľa NEX DualBook";
const MAIL = "Skúšobný e-mail";
const WAITS = "čaká na NEX DualBook 0.5.0 v UAT — teraz tam beží 0.4.0";
const WHY = "Poštový server ešte nie je nastavený.";
const SECTIONS = [
  {
    title: START,
    screen: "**Stav načítania**",
    data: null,
    steps: ["Otvorte `https://<adresa-inštalácie>/sync` (**Stav načítania**) a kliknite **Načítať teraz**."],
    expected: ["Začiatok je **podľa NEX DualBook**."],
    requires: "NEX DualBook 0.5.0",
  },
  { title: MAIL, screen: "Nastavenia", data: null, steps: ["Kliknite **Poslať skúšobný e-mail**."], expected: ["E-mail príde."] },
];
const URL = "https://uat-mager-finance.icc.sk";
const ROW = {
  customer_id: "c1",
  customer_name: "MÁGERSTAV s.r.o.",
  uat_version: "0.2.0",
  uat_versions_to_test: ["0.2.0"],
  uat_url: URL,
} as unknown as DeployMatrixRow;

function progress(over: Partial<UatProgress> = {}): UatProgress {
  return {
    version_number: "0.2.0",
    items: [START, MAIL],
    checks: [],
    tested: 0,
    total: 2,
    untested: [MAIL],
    broken: [],
    waiting: { [START]: WAITS },
    ...over,
  };
}

beforeEach(() => {
  for (const fn of [...Object.values(deploy), ...Object.values(poradca)]) fn.mockReset();
  window.sessionStorage.clear();
  deploy.getUatGuide.mockResolvedValue({
    version_number: "0.2.0",
    source: "guide",
    sections: SECTIONS,
    addresses: [{ customer_id: "c1", placeholder: "<adresa-inštalácie>", url: URL }],
    logins: [],
    changes: [],
  });
  poradca.getPoradcaStatusApi.mockResolvedValue({ ready: true, problems: [] });
});

const walkthrough = (onAccept = vi.fn()) =>
  render(<UatWalkthrough appName="NEX Inbox" byTicket={false} slug="nex-finance" row={ROW} version="0.2.0" onAccept={onAccept} />);

describe("Sprievodca goes on past a change that cannot be tried now (DEV-690)", () => {
  it("a change waiting for another app is skipped, and its chip says why", async () => {
    deploy.getUatChecks.mockResolvedValue(progress());
    walkthrough();

    expect(await screen.findByText("Zmena 2 z 2")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: MAIL })).toBeInTheDocument();
    const chip = within(screen.getByRole("list", { name: "Zmeny na vyskúšanie" })).getByText(/1\. Začiatok evidencie/);
    expect(chip).toHaveTextContent(`1. ${START} · neskôr`);
    expect(chip).toHaveAttribute("title", `Teraz sa nedá vyskúšať — ${WAITS}`);
  });

  it("„Teraz sa nedá vyskúšať“ postpones the change with why and goes on", async () => {
    deploy.getUatChecks.mockResolvedValue(progress({ waiting: {}, untested: [START, MAIL] }));
    deploy.setUatCheck.mockResolvedValue(
      progress({ waiting: {}, untested: [MAIL], postponed: [START], checks: [{ item: START, status: "postponed", note: WHY, updated_at: "" }] }),
    );
    walkthrough();

    fireEvent.click(await screen.findByRole("button", { name: "Teraz sa nedá vyskúšať" }));
    const go = screen.getByRole("button", { name: "Odložiť a pokračovať" });
    expect(go).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox", { name: "Prečo sa to teraz nedá vyskúšať" }), { target: { value: `  ${WHY} ` } });
    fireEvent.click(go);

    expect(await screen.findByText("Zmena 2 z 2")).toBeInTheDocument();
    expect(deploy.setUatCheck).toHaveBeenCalledWith("c1", {
      version_number: "0.2.0",
      item: START,
      status: "postponed",
      note: WHY,
      clear: null,
    });
    expect(poradca.createPoradcaConversationApi).not.toHaveBeenCalled();
  });

  it("a note written for one box does not travel to the other", async () => {
    deploy.getUatChecks.mockResolvedValue(progress({ waiting: {}, untested: [START, MAIL] }));
    walkthrough();

    fireEvent.click(await screen.findByRole("button", { name: "Teraz sa nedá vyskúšať" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Prečo sa to teraz nedá vyskúšať" }), { target: { value: WHY } });
    fireEvent.click(screen.getByRole("button", { name: "Nefunguje" }));

    expect(screen.getByRole("textbox", { name: "Čo sa stalo" })).toHaveValue("");
    fireEvent.change(screen.getByRole("textbox", { name: "Čo sa stalo" }), { target: { value: "Tlačidlo chýba." } });
    fireEvent.click(screen.getByRole("button", { name: "Teraz sa nedá vyskúšať" }));
    expect(screen.getByRole("textbox", { name: "Prečo sa to teraz nedá vyskúšať" })).toHaveValue("");
  });

  it("the summary names what is left for later and offers „Akceptovať“, not „Všetko funguje“", async () => {
    const onAccept = vi.fn();
    deploy.getUatChecks.mockResolvedValue(
      progress({ untested: [], tested: 1, checks: [{ item: MAIL, status: "tested", clear: true, updated_at: "" }] }),
    );
    walkthrough(onAccept);

    expect(await screen.findByText("Súhrn skúšky")).toBeInTheDocument();
    expect(screen.getByText(new RegExp(`Teraz sa nedá vyskúšať: ${START} \\(${WAITS}\\)`))).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Všetko funguje — Akceptovať" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Akceptovať" }));
    expect(onAccept).toHaveBeenCalledWith(ROW);
  });
});

describe("the list says why a change cannot be tried now (DEV-690)", () => {
  it("waiting and postponed, each with why", async () => {
    deploy.getUatChecks.mockResolvedValue(
      progress({ untested: [], postponed: [MAIL], checks: [{ item: MAIL, status: "postponed", note: WHY, updated_at: "" }] }),
    );
    render(
      <MemoryRouter>
        <UatGuidePanel appName="NEX Inbox" byTicket={false} slug="nex-finance" versions={["0.2.0"]} rows={[ROW]} />
      </MemoryRouter>,
    );

    const start = (await screen.findByRole("heading", { name: START })).closest("li") as HTMLElement;
    expect(within(start).getByText(`Teraz sa nedá vyskúšať — ${WAITS}.`)).toBeInTheDocument();
    const mail = screen.getByRole("heading", { name: MAIL }).closest("li") as HTMLElement;
    expect(within(mail).getByText("Odložené — Poštový server ešte nie je nastavený.")).toBeInTheDocument();
    expect(within(mail).getByRole("checkbox", { name: "Vyskúšané" })).not.toBeChecked();
  });
});

describe("the acceptance names what waits and what was postponed (DEV-690)", () => {
  it("each with why, before what was not tried", () => {
    const found = progress({
      untested: [],
      postponed: [MAIL],
      checks: [{ item: MAIL, status: "postponed", note: WHY, updated_at: "" }],
    });

    expect(acceptanceTesting(found)).toBe(
      `Otestované 0 z 2. Čaká: ${START} (${WAITS}). Odložené: ${MAIL} (Poštový server ešte nie je nastavený). `,
    );
  });

  it("across versions each is named with its version", () => {
    const combined = combineProgress([progress({ version_number: "0.1.1", waiting: {} }), progress()]);

    expect(combined.waiting).toEqual({ [`0.2.0: ${START}`]: WAITS });
  });
});

describe("the guide's **…** reads bold (DEV-691)", () => {
  it("in the steps, the outcome and the screen of Sprievodca — and the address in the same step stays a link", async () => {
    deploy.getUatChecks.mockResolvedValue(progress({ waiting: {}, untested: [START, MAIL] }));
    walkthrough();

    const step = (await screen.findByText(/a kliknite/)).closest("li") as HTMLElement;
    expect(within(step).getByText("Načítať teraz").tagName).toBe("STRONG");
    expect(within(step).getByText("Stav načítania").tagName).toBe("STRONG");
    expect(within(step).getByRole("link", { name: `${URL}/sync` })).toBeInTheDocument();
    expect(step.textContent).not.toContain("**");
    expect(screen.getByText("podľa NEX DualBook").tagName).toBe("STRONG");
    expect(document.body.textContent).not.toContain("**");
  });

  it("an address in bold is a bold link, without the stars around it", async () => {
    deploy.getUatGuide.mockResolvedValue({
      version_number: "0.2.0",
      source: "guide",
      sections: [
        { title: MAIL, screen: null, data: null, steps: ["Otvorte **https://<adresa-inštalácie>/sync** a pozrite stav."], expected: ["Stav je v poriadku."] },
      ],
      addresses: [{ customer_id: "c1", placeholder: "<adresa-inštalácie>", url: URL }],
      logins: [],
      changes: [],
    });
    deploy.getUatChecks.mockResolvedValue(progress({ items: [MAIL], waiting: {}, untested: [MAIL], total: 1 }));
    walkthrough();

    const link = await screen.findByRole("link", { name: `${URL}/sync` });
    expect(link.closest("strong")).not.toBeNull();
    expect((link.closest("li") as HTMLElement).textContent).toBe(`Otvorte ${URL}/sync a pozrite stav.`);
  });

  it("a lone ** stays as written", async () => {
    deploy.getUatGuide.mockResolvedValue({
      version_number: "0.2.0",
      source: "guide",
      sections: [{ title: MAIL, screen: null, data: null, steps: ["Zadajte heslo **** a potvrďte."], expected: ["E-mail **príde."] }],
      addresses: [],
      logins: [],
      changes: [],
    });
    deploy.getUatChecks.mockResolvedValue(progress({ items: [MAIL], waiting: {}, untested: [MAIL], total: 1 }));
    walkthrough();

    expect(await screen.findByText("Zadajte heslo **** a potvrďte.")).toBeInTheDocument();
    expect(screen.getByText(/E-mail \*\*príde\./)).toBeInTheDocument();
  });
});
