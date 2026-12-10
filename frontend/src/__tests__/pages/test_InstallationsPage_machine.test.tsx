/**
 * DEV-404 — a PROD installation says the machine it was deployed to and that the customer is to be on another machine
 * where nothing is deployed. Director 16.11.2026: „Súhlasím, založ, ale teraz nerob.“; 18.11.2026 in the batch.
 * DEV-659 — the machine is a column „Server“ of its own, not a second line under the version; a deploy that recorded none
 * shows the customer's machine of today greyed and saying so. The Director, 07.12.2026: „…aby aj tu riadky boli zúžené na
 * minimum … pre prod pridajme ešte stĺpec SERVER…“; point 3 approved with the batch 10.12.2026: „Súhlasím“.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { listInstallationsApi, getInstallationStatusApi } = vi.hoisted(() => ({
  listInstallationsApi: vi.fn(),
  getInstallationStatusApi: vi.fn(),
}));
vi.mock("@/services/api/installations", () => ({ listInstallationsApi, getInstallationStatusApi }));
const { uatLaunch } = vi.hoisted(() => ({ uatLaunch: vi.fn() }));
vi.mock("@/services/api/deploy", () => ({ uatLaunch }));

import InstallationsPage from "@/pages/InstallationsPage";
import { useActiveContextStore } from "@/store/activeContextStore";

/** The text a person reads beside the project's badge (DEV-718) — the badge's abbreviation left out. */
function withoutBadge(el: Element | undefined | null): string | undefined {
  if (!el) return undefined;
  const copy = el.cloneNode(true) as Element;
  copy.querySelectorAll("[data-project-badge]").forEach((badge) => badge.remove());
  return copy.textContent ?? undefined;
}


const env = (version: string, url: string, extra = {}) => ({
  version,
  url,
  links: [],
  last_attempt_failed: false,
  opens: "link",
  ...extra,
});

const GROUPS = [
  {
    key: "icc",
    name: "ICC s.r.o.",
    apps: [
      {
        customer_id: "c-icc-career",
        project_slug: "career-asistent",
        project_name: "Career Asistent",
        uat: env("1.0.0", "https://uat-icc-career-asistent.isnex.eu", { machine: "ANDROS" }),
        prod: env("1.0.0", "https://icc-career-asistent.isnex.eu", { machine: "ANDROS", planned_machine: "MAGER" }),
      },
      {
        customer_id: "c-icc-legal",
        project_slug: "nex-legal-watch",
        project_name: "NEX Legal Watch",
        uat: null,
        prod: env("0.1.0", "https://icc-legal-watch.icc.sk", { machine: null, customer_machine: "MAGER" }),
      },
    ],
  },
];

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/instalacie"]}>
      <Routes>
        <Route path="/instalacie" element={<InstallationsPage />} />
        <Route path="/uat" element={<p>Stránka UAT</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  listInstallationsApi.mockReset();
  getInstallationStatusApi.mockReset();
  listInstallationsApi.mockResolvedValue(GROUPS);
  getInstallationStatusApi.mockResolvedValue({ state: "up", version: "1.0.0", detail: "" });
  useActiveContextStore.getState().setSelectedProject(null);
});

async function row(app: string): Promise<HTMLElement> {
  const icc = await screen.findByRole("region", { name: "ICC s.r.o." });
  const rows = within(icc).getAllByRole("row").slice(1);
  return rows.find((r) => withoutBadge(within(r).getAllByRole("cell")[0]) === app) as HTMLElement;
}

function serverOf(r: HTMLElement): HTMLElement {
  return within(r).getAllByRole("cell").at(-1) as HTMLElement;
}

describe("Inštalácie — stroj nasadenia v stĺpci Server (DEV-404, DEV-659)", () => {
  it("the PROD machine stands in its own column and no line under the version names it", async () => {
    renderPage();

    const career = await row("Career Asistent");
    const icc = screen.getByRole("region", { name: "ICC s.r.o." });

    expect(within(icc).getByRole("columnheader", { name: "Server" })).toBeInTheDocument();
    expect(serverOf(career)).toHaveTextContent(/^ANDROS$/);
    expect(within(career).queryByText(/na stroji ANDROS/)).toBeNull();
    expect(within(career).getByText("zákazník má byť na stroji MAGER — tam nenasadené")).toBeInTheDocument();
  });

  it("a deploy that recorded no machine shows the customer's machine greyed, and says why on hover", async () => {
    renderPage();

    const legal = await row("NEX Legal Watch");
    const server = within(serverOf(legal)).getByText("MAGER");

    expect(server).toHaveAttribute("title", "nasadenie stroj nezaznamenalo — podľa nastavenia zákazníka");
    expect(server.className).toContain("text-muted");
    expect(within(legal).queryByText("stroj nezaznamenaný")).toBeNull();
    expect(within(legal).queryByText(/zákazník má byť/)).toBeNull();
  });

  it("with only UAT shown there is no Server column", async () => {
    renderPage();
    await row("Career Asistent");

    fireEvent.change(screen.getByLabelText(/Prostredie/), { target: { value: "uat" } });

    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).not.toContain("Server");
  });
});
