/**
 * DEV-690 — a change that cannot be tried now: one waiting for another app in the customer's UAT, or one the Manažér
 * postpones with why; its card says why, and the acceptance names both. DEV-982 — on the cards that replaced Sprievodca.
 * DEV-691 — the guide's `**…**` reads bold, not as stars.
 *
 * 09.12.2026 NEX Finance 0.2.0 on UAT MÁGERSTAV: Sprievodca stopped on its first change, which needs NEX DualBook 0.5.0
 * in the customer's UAT, and offered only „Funguje“ and „Nefunguje“; every step showed „kliknite **Načítať teraz**“.
 * Director: „Súhlasím, založ tikety a implementuj celý balík.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { deploy } = vi.hoisted(() => ({
  deploy: { getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() },
}));
vi.mock("@/services/api/deploy", () => deploy);
vi.mock("@/services/api/planeTickets", () => ({ filePreparedTicketApi: vi.fn() }));

import UatCards from "@/components/deploy/UatCards";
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
  {
    title: MAIL,
    screen: "Nastavenia",
    data: null,
    steps: ["Kliknite **Poslať skúšobný e-mail**."],
    expected: ["E-mail príde."],
  },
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
  for (const fn of Object.values(deploy)) fn.mockReset();
  window.sessionStorage.clear();
  deploy.getUatGuide.mockResolvedValue({
    version_number: "0.2.0",
    source: "guide",
    sections: SECTIONS,
    addresses: [{ customer_id: "c1", placeholder: "<adresa-inštalácie>", url: URL }],
    logins: [],
    changes: [],
  });
});

const cards = () =>
  render(
    <UatCards
      appName="NEX Inbox"
      byTicket={false}
      slug="nex-finance"
      rows={[ROW]}
      onAccept={vi.fn()}
      onProd={vi.fn()}
    />,
  );

/** The card of a change, opened. */
async function opened(title: string): Promise<HTMLElement> {
  const button = await screen.findByRole("button", { name: new RegExp(title) });
  if (button.getAttribute("aria-expanded") === "false") fireEvent.click(button);
  return button.closest("li") as HTMLElement;
}

describe("a card that cannot be tried now says why (DEV-690)", () => {
  it("a change waiting for another app says so on the card and why inside", async () => {
    deploy.getUatChecks.mockResolvedValue(progress());
    cards();

    await waitFor(() =>
      expect(screen.getByRole("button", { name: new RegExp(START) })).toHaveTextContent("Teraz sa nedá"),
    );
    expect(screen.getByRole("button", { name: new RegExp(MAIL) })).toHaveTextContent("Čaká");
    expect(within(await opened(START)).getByText(`Teraz sa nedá vyskúšať — ${WAITS}.`)).toBeInTheDocument();
  });

  it("„Teraz sa nedá vyskúšať“ postpones the change with why", async () => {
    deploy.getUatChecks.mockResolvedValue(progress({ waiting: {}, untested: [START, MAIL] }));
    deploy.setUatCheck.mockResolvedValue(
      progress({
        waiting: {},
        untested: [MAIL],
        postponed: [START],
        checks: [{ item: START, status: "postponed", note: WHY, updated_at: "" }],
      }),
    );
    cards();
    const card = within(await opened(START));

    fireEvent.click(await card.findByRole("button", { name: "Teraz sa nedá vyskúšať" }));
    const go = card.getByRole("button", { name: "Odložiť" });
    expect(go).toBeDisabled();
    fireEvent.change(card.getByRole("textbox", { name: "Prečo sa to teraz nedá vyskúšať" }), {
      target: { value: `  ${WHY} ` },
    });
    fireEvent.click(go);

    await waitFor(() => expect(screen.getByRole("button", { name: new RegExp(START) })).toHaveTextContent("Odložené"));
    expect(deploy.setUatCheck).toHaveBeenCalledWith("c1", {
      version_number: "0.2.0",
      item: START,
      status: "postponed",
      note: WHY,
    });
    expect(card.getByText(`Odložené — ${WHY.replace(/\.$/, "")}.`)).toBeInTheDocument();
    expect(card.getByRole("button", { name: "Zrušiť záznam" })).toBeInTheDocument();
  });

  it("a note written for one box does not travel to the other", async () => {
    deploy.getUatChecks.mockResolvedValue(progress({ waiting: {}, untested: [START, MAIL] }));
    cards();
    const card = within(await opened(START));

    fireEvent.click(await card.findByRole("button", { name: "Teraz sa nedá vyskúšať" }));
    fireEvent.change(card.getByRole("textbox", { name: "Prečo sa to teraz nedá vyskúšať" }), {
      target: { value: WHY },
    });
    fireEvent.click(card.getByRole("button", { name: "Nefunguje" }));

    expect(card.getByRole("textbox", { name: "Čo sa stalo?" })).toHaveValue("");
    fireEvent.change(card.getByRole("textbox", { name: "Čo sa stalo?" }), { target: { value: "Tlačidlo chýba." } });
    fireEvent.click(card.getByRole("button", { name: "Teraz sa nedá vyskúšať" }));
    expect(card.getByRole("textbox", { name: "Prečo sa to teraz nedá vyskúšať" })).toHaveValue("");
  });

  it("waiting and postponed, each with why, and a postponed change can still be found working", async () => {
    deploy.getUatChecks.mockResolvedValue(
      progress({
        untested: [],
        postponed: [MAIL],
        checks: [{ item: MAIL, status: "postponed", note: WHY, updated_at: "" }],
      }),
    );
    cards();

    expect(within(await opened(START)).getByText(`Teraz sa nedá vyskúšať — ${WAITS}.`)).toBeInTheDocument();
    const mail = await opened(MAIL);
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
  it("in the steps, the outcome and the screen of the card — and the address in the same step stays a link", async () => {
    deploy.getUatChecks.mockResolvedValue(progress({ waiting: {}, untested: [START, MAIL] }));
    cards();
    await opened(START);
    await opened(MAIL);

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
        {
          title: MAIL,
          screen: null,
          data: null,
          steps: ["Otvorte **https://<adresa-inštalácie>/sync** a pozrite stav."],
          expected: ["Stav je v poriadku."],
        },
      ],
      addresses: [{ customer_id: "c1", placeholder: "<adresa-inštalácie>", url: URL }],
      logins: [],
      changes: [],
    });
    deploy.getUatChecks.mockResolvedValue(progress({ items: [MAIL], waiting: {}, untested: [MAIL], total: 1 }));
    cards();
    await opened(MAIL);

    const link = await screen.findByRole("link", { name: `${URL}/sync` });
    expect(link.closest("strong")).not.toBeNull();
    expect((link.closest("li") as HTMLElement).textContent).toBe(`Otvorte ${URL}/sync a pozrite stav.`);
  });

  it("a lone ** stays as written", async () => {
    deploy.getUatGuide.mockResolvedValue({
      version_number: "0.2.0",
      source: "guide",
      sections: [
        {
          title: MAIL,
          screen: null,
          data: null,
          steps: ["Zadajte heslo **** a potvrďte."],
          expected: ["E-mail **príde."],
        },
      ],
      addresses: [],
      logins: [],
      changes: [],
    });
    deploy.getUatChecks.mockResolvedValue(progress({ items: [MAIL], waiting: {}, untested: [MAIL], total: 1 }));
    cards();
    await opened(MAIL);

    expect(await screen.findByText("Zadajte heslo **** a potvrďte.")).toBeInTheDocument();
    expect(screen.getByText(/E-mail \*\*príde\./)).toBeInTheDocument();
  });
});
