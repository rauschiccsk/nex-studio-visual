/**
 * DEV-769 — a „UAT tester“ account tries UAT and records what it found, and nothing else.
 *
 * Director 16.12.2026: „Chcel by som však aby sme opravili kokpit tak, aby si mohol plnohodnotne otestovať celý UAT.“ —
 * „Súhlasím, založ tikety a začni rolou UAT tester.“ The backend refuses a tester everything but the UAT tests
 * (tests/test_DEV769_a_uat_tester_only_tries_uat.py); these hold that its window offers nothing else either: its own
 * window, the projects running in UAT, no deploy, adoption, postponement, Poradca or acceptance — and „Nefunguje“ goes
 * straight to the ticket „Nefunguje v UAT“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { useState } from "react";
import "@testing-library/jest-dom/vitest";

const { customers, deploy, poradca, projects, users } = vi.hoisted(() => ({
  customers: { getCustomerSettingsContract: vi.fn(), listCustomers: vi.fn(), updateCustomer: vi.fn() },
  deploy: {
    getInstallationDrift: vi.fn(() => new Promise(() => {})),
    getDeployMatrix: vi.fn(),
    deployCustomer: vi.fn(),
    acceptCustomerUat: vi.fn(),
    uatLaunch: vi.fn(),
    getDeployProgress: vi.fn(),
    getUatGuide: vi.fn(),
    getUatChecks: vi.fn(),
    setUatCheck: vi.fn(),
  },
  poradca: {
    askPoradcaApi: vi.fn(),
    createPoradcaConversationApi: vi.fn(),
    getPoradcaStatusApi: vi.fn(),
    continueWithDedoApi: vi.fn(),
  },
  projects: { listProjectsApi: vi.fn() },
  users: { listUatTestersApi: vi.fn(), setUatTesterApi: vi.fn() },
}));
vi.mock("@/services/api/customers", () => customers);
vi.mock("@/services/api/deploy", () => deploy);
vi.mock("@/services/api/poradca", () => poradca);
vi.mock("@/services/api/projects", () => projects);
vi.mock("@/services/api/users", () => users);
vi.mock("@/hooks/usePoradcaConversation", () => ({
  usePoradcaConversation: () => {
    const [detail, setDetail] = useState<unknown>(null);
    return { detail, setDetail, error: null, reload: vi.fn() };
  },
}));
vi.mock("@/components/poradca/PoradcaComposer", () => ({ default: () => <div>pole Poradcu</div> }));
vi.mock("@/components/planeTickets/PreparedTicketDialog", () => ({
  default: ({ prepared }: { prepared: { title: string; source: string; uatCheck?: { item: string } } }) => (
    <div role="dialog" aria-label="Pripravený tiket">
      {prepared.title} · {prepared.source} · {prepared.uatCheck?.item}
    </div>
  ),
}));

import { useAuthStore } from "@/store/authStore";
import DeployMatrixPage, { TESTER_INTRO, TESTER_MISSING, UAT_SETTINGS_SAVED } from "@/components/deploy/DeployMatrixPage";
import UatWalkthrough, { TESTER_DONE, UatWalkthroughSection } from "@/components/deploy/UatWalkthrough";
import UatGuidePanel, { TESTER_LEAVES_POSTPONED } from "@/components/deploy/UatGuidePanel";
import UatTesterPanel from "@/components/settings/UatTesterPanel";
import { useActiveContextStore } from "@/store/activeContextStore";
import type { DeployMatrix, DeployMatrixRow, DeployMissing, UatProgress } from "@/types/deploy";

const TESTER = { id: "t1", username: "dedo", email: "dedo@example.com", role: "shu", uat_tester: true };
const MANAZER = { id: "m1", username: "manazer", email: "manazer@example.com", role: "ri", uat_tester: false };

function signIn(user: typeof TESTER | typeof MANAZER) {
  useAuthStore.setState({ token: "t", user: user as never });
}

const SECTIONS = [
  { title: "Nová oblasť", screen: "Oblasti", data: null, steps: ["Klikni Nová oblasť."], expected: ["Oblasť je v zozname."] },
  { title: "Export do PDF", screen: "Vedomosť", data: null, steps: ["Klikni Export."], expected: ["PDF má text."] },
];
const ROW = {
  customer_id: "c1",
  customer_name: "ICC",
  uat_version: "1.3.0",
  uat_versions_to_test: ["1.3.0"],
  uat_url: "https://uat-icc-knowledge.icc.sk",
  accepted_versions: [],
} as unknown as DeployMatrixRow;

// DEV-839: the server says who recorded a check by the person's name and by the account's id — the name is not the
// account's user name, so the panel knows its own records by the id.
function progress(
  checks: { item: string; status: string; note?: string | null; checked_by?: string; checked_by_id?: string }[],
): UatProgress {
  const tested = checks.filter((c) => c.status === "tested").map((c) => c.item);
  return {
    version_number: "1.3.0",
    items: SECTIONS.map((s) => s.title),
    checks: checks.map((c) => ({ note: null, checked_by: "Manažér Projektu", checked_by_id: "m1", updated_at: "2026-12-16T10:00:00Z", ...c })),
    tested: tested.length,
    total: SECTIONS.length,
    untested: SECTIONS.map((s) => s.title).filter((t) => !tested.includes(t)),
    broken: checks.filter((c) => c.status === "broken").map((c) => c.item),
  } as unknown as UatProgress;
}

beforeEach(() => {
  for (const group of [customers, deploy, poradca, projects, users]) for (const fn of Object.values(group)) fn.mockReset();
  window.sessionStorage.clear();
  deploy.getUatGuide.mockResolvedValue({ source: "guide", sections: SECTIONS, addresses: [], logins: [] });
  deploy.getDeployProgress.mockResolvedValue({ bezi: false, krok: null, trva_sekund: 0, krok_trva_sekund: 0 });
  // DEV-955: the Manažér's card compares the installation with its version; never answering keeps it out of here.
  deploy.getInstallationDrift.mockReturnValue(new Promise(() => {}));
  poradca.getPoradcaStatusApi.mockResolvedValue({ ready: true, problems: [] });
  signIn(TESTER);
});

// ── the UAT tab ─────────────────────────────────────────────────────────────────────────────────────────────────────

function matrix(): DeployMatrix {
  const row = (id: string, name: string, version: string | null) => ({
    customer_id: id,
    customer_name: name,
    customer_slug: id,
    subdomain: id,
    uat_version: version,
    prod_version: null,
    uat_last_attempt_failed: false,
    prod_last_attempt_failed: false,
    uat_last_deploy_at: null,
    uat_last_deploy_detail: null,
    uat_last_deploy_warnings: [],
    prod_last_deploy_at: null,
    prod_last_deploy_detail: null,
    prod_last_deploy_warnings: [],
    accepted_versions: [],
    uat_url: version ? `https://uat-${id}.icc.sk` : null,
    prod_url: null,
  });
  return {
    project_slug: "nex-knowledge",
    auth_mode: "password",
    verified_versions: ["1.3.0"],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
    can_accept: false,
    can_deploy_prod: false,
    can_deploy: false,
    // The second customer has nothing NSV runs there — the Manažér is offered to adopt its installation.
    rows: [row("icc", "ICC", "1.3.0"), row("mager", "MÁGERSTAV", null)],
  } as unknown as DeployMatrix;
}

function renderTab(over: Partial<DeployMatrix> = {}, environment: "uat" | "prod" = "uat") {
  useActiveContextStore.setState({ selectedProject: { slug: "nex-knowledge", name: "NEX Knowledge" } });
  deploy.getDeployMatrix.mockResolvedValue({ ...matrix(), ...over });
  deploy.getUatGuide.mockReturnValue(new Promise(() => {}));
  deploy.getUatChecks.mockReturnValue(new Promise(() => {}));
  return render(
    <MemoryRouter>
      <DeployMatrixPage environment={environment} />
    </MemoryRouter>,
  );
}

describe("the UAT tab of a tester", () => {
  // DEV-929 — since 25.12.2026 the tester deploys to UAT (the server says so in `can_deploy`); the adoption and the
  // acceptance stay the Manažér's.
  it("says what a tester does, offers the UAT deploy and no adoption or acceptance", async () => {
    renderTab({ can_deploy: true });

    expect(within(await screen.findByRole("table")).getByText("MÁGERSTAV")).toBeInTheDocument();
    // The intro follows the project's name in the same line.
    expect(screen.getByText((text) => text.includes(TESTER_INTRO))).toBeInTheDocument();
    expect(screen.getAllByText("Nasadiť verziu").length).toBeGreaterThan(0);
    expect(screen.getByRole("columnheader", { name: "Akcie" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Nasadiť/ }).length).toBe(2);
    expect(screen.queryByRole("button", { name: /Prevziať inštaláciu/ })).toBeNull();
    for (const accept of screen.getAllByRole("button", { name: /Akceptovať/ })) expect(accept).toBeDisabled();
    expect(screen.getAllByRole("button", { name: "Nastavenia UAT…" }).length).toBe(2);
  });

  it("stores the UAT settings of a customer and says when the installation gets them", async () => {
    customers.getCustomerSettingsContract.mockResolvedValue({
      settings: [{ key: "PLANE_URL", kind: "customer", required: true, label: "Adresa Plane" }],
      problems: [],
      legacy_admin: false,
    });
    customers.listCustomers.mockResolvedValue([{ id: "icc", settings: { PLANE_URL: "https://plane.test" }, secret_settings_set: [] }]);
    customers.updateCustomer.mockResolvedValue({});
    renderTab({ can_deploy: true });

    const [first] = await screen.findAllByRole("button", { name: "Nastavenia UAT…" });
    fireEvent.click(first as HTMLElement);
    fireEvent.change(await screen.findByLabelText("Adresa Plane"), { target: { value: "https://127.0.0.1:9" } });
    fireEvent.click(screen.getByRole("button", { name: "Uložiť pre UAT" }));

    expect(await screen.findByText(`✓ ${UAT_SETTINGS_SAVED}`)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(customers.updateCustomer.mock.calls).toEqual([["icc", { settings: { PLANE_URL: "https://127.0.0.1:9" } }]]);
    await waitFor(() => expect(deploy.getDeployMatrix).toHaveBeenCalledTimes(2));
  });

  it("reads what the deploy waits for and is sent to its own window, not the Manažér's form", async () => {
    const said = "Zákazníkovi chýbajú povinné nastavenia: Adresa Plane.";
    const [icc, mager] = matrix().rows as [DeployMatrixRow, DeployMatrixRow];
    const missing: DeployMissing = {
      settings: [{ key: "PLANE_URL", kind: "customer", label: "Adresa Plane" }],
      admin_password: false,
      apps: [],
      said: [said],
    };
    renderTab({ can_deploy: true, rows: [{ ...icc, uat_missing: missing }, mager] });

    expect(await screen.findByText(said)).toBeInTheDocument();
    expect(screen.getByText(TESTER_MISSING)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Čo zákazníkovi chýba pred nasadením" })).toBeNull();
  });

  it("the PROD tab offers a tester nothing to operate", async () => {
    renderTab({ can_deploy: true }, "prod");

    expect(within(await screen.findByRole("table")).getByText("MÁGERSTAV")).toBeInTheDocument();
    expect(screen.queryAllByText("Nasadiť verziu")).toEqual([]);
    expect(screen.queryByRole("button", { name: /^Nasadiť/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Nastavenia UAT…" })).toBeNull();
  });

  it("the Manažér's tab is as it was", async () => {
    signIn(MANAZER);
    renderTab();

    expect(within(await screen.findByRole("table")).getByText("MÁGERSTAV")).toBeInTheDocument();
    expect(screen.queryByText((text) => text.includes(TESTER_INTRO))).toBeNull();
    expect(screen.getAllByText("Nasadiť verziu").length).toBeGreaterThan(0);
    expect(screen.getByRole("columnheader", { name: "Akcie" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Prevziať inštaláciu/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Nastavenia UAT…" })).toBeNull();
  });
});

// ── the walkthrough ─────────────────────────────────────────────────────────────────────────────────────────────────

function walk(tester: boolean) {
  return render(
    <UatWalkthrough
      appName="NEX Knowledge"
      byTicket={false}
      slug="nex-knowledge"
      row={ROW}
      version="1.3.0"
      onAccept={vi.fn()}
      tester={tester}
    />,
  );
}

describe("the walkthrough of a tester", () => {
  it("has no Poradca and no postponement — asks nothing of Poradca at all", async () => {
    deploy.getUatChecks.mockResolvedValue(progress([]));
    walk(true);

    expect(await screen.findByText("Zmena 1 z 2")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Funguje" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Nefunguje" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Teraz sa nedá vyskúšať" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Poradca pri skúške" })).toBeNull();
    expect(poradca.getPoradcaStatusApi).not.toHaveBeenCalled();
  });

  it("„Nefunguje“ records what happened and prepares the ticket „Nefunguje v UAT“ of that change", async () => {
    deploy.getUatChecks.mockResolvedValue(progress([]));
    deploy.setUatCheck.mockResolvedValue(progress([{ item: "Nová oblasť", status: "broken", note: "Oblasť chýba." }]));
    walk(true);

    fireEvent.click(await screen.findByRole("button", { name: "Nefunguje" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Čo sa stalo" }), { target: { value: "Oblasť chýba." } });
    fireEvent.click(screen.getByRole("button", { name: "Zapísať a pripraviť tiket" }));

    const ticket = await screen.findByRole("dialog", { name: "Pripravený tiket" });
    expect(ticket).toHaveTextContent("Nefunguje v UAT: Nová oblasť · uat · Nová oblasť");
    expect(deploy.setUatCheck).toHaveBeenCalledWith("c1", {
      version_number: "1.3.0",
      item: "Nová oblasť",
      status: "broken",
      note: "Oblasť chýba.",
      clear: null,
    });
    expect(poradca.createPoradcaConversationApi).not.toHaveBeenCalled();
    expect(poradca.askPoradcaApi).not.toHaveBeenCalled();
  });

  it("„Nie celkom“ records what was unclear, without Poradca", async () => {
    deploy.getUatChecks.mockResolvedValue(progress([]));
    deploy.setUatCheck.mockResolvedValue(progress([{ item: "Nová oblasť", status: "tested", note: "Kde je Uložiť?" }]));
    walk(true);

    fireEvent.click(await screen.findByRole("button", { name: "Funguje" }));
    fireEvent.click(screen.getByRole("button", { name: "Nie celkom" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Čo nebolo jasné" }), { target: { value: "Kde je Uložiť?" } });
    fireEvent.click(screen.getByRole("button", { name: "Zapísať" }));

    await waitFor(() => expect(screen.queryByRole("group", { name: "Bolo to pre teba jasné?" })).toBeNull());
    expect(deploy.setUatCheck).toHaveBeenCalledWith("c1", {
      version_number: "1.3.0",
      item: "Nová oblasť",
      status: "tested",
      note: "Kde je Uložiť?",
      clear: false,
    });
    expect(poradca.createPoradcaConversationApi).not.toHaveBeenCalled();
  });

  it("ends by saying the acceptance is the Manažér's — no „Akceptovať“", async () => {
    deploy.getUatChecks.mockResolvedValue(
      progress([
        { item: "Nová oblasť", status: "tested" },
        { item: "Export do PDF", status: "tested" },
      ]),
    );
    walk(true);

    expect(await screen.findByText(TESTER_DONE)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Akceptovať/ })).toBeNull();
  });

  it("the Manažér's walkthrough ends in „Akceptovať“ as it did", async () => {
    signIn(MANAZER);
    deploy.getUatChecks.mockResolvedValue(
      progress([
        { item: "Nová oblasť", status: "tested" },
        { item: "Export do PDF", status: "tested" },
      ]),
    );
    walk(false);

    expect(await screen.findByRole("button", { name: "Všetko funguje — Akceptovať" })).toBeInTheDocument();
    expect(screen.queryByText(TESTER_DONE)).toBeNull();
  });

  it("a version tried through offers a tester to try again, not to accept it or go on to PROD", async () => {
    const done = progress([
      { item: "Nová oblasť", status: "tested" },
      { item: "Export do PDF", status: "tested" },
    ]);
    deploy.getUatChecks.mockResolvedValue(done);
    const section = (tester: boolean) => (
      <UatWalkthroughSection
        slug="nex-knowledge"
        rows={[ROW]}
        onAccept={vi.fn()}
        onProd={vi.fn()}
        byTicket={false}
        appName="NEX Knowledge"
        tester={tester}
      />
    );
    const { rerender } = render(section(false));
    expect(await screen.findByRole("button", { name: /^Akceptovať — 1\.3\.0/ })).toBeInTheDocument();

    rerender(section(true));
    expect(screen.getByRole("button", { name: "Skúšať znova" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Akceptovať/ })).toBeNull();
  });
});

// ── the guide panel ─────────────────────────────────────────────────────────────────────────────────────────────────

describe("the test guide of a tester", () => {
  const CARDS = ["Odložená", "Cudzia chyba", "Moja chyba", "Cudzie vyskúšané", "Moje vyskúšané"];

  function renderPanel(tester: boolean) {
    deploy.getUatGuide.mockResolvedValue({
      version_number: "1.3.0",
      source: "guide",
      sections: CARDS.map((title) => ({ title, screen: null, data: null, steps: ["Skús."], expected: ["Funguje."] })),
      nothing_to_test: null,
      changes: [],
      logins: [],
    });
    deploy.getUatChecks.mockResolvedValue({
      ...progress([
        { item: "Odložená", status: "postponed", note: "Čaká na VERTECO" },
        { item: "Cudzia chyba", status: "broken", note: "Chýba." },
        { item: "Moja chyba", status: "broken", note: "Padá.", checked_by: "Skúšobný Tester", checked_by_id: "t1" },
        { item: "Cudzie vyskúšané", status: "tested" },
        { item: "Moje vyskúšané", status: "tested", checked_by: "Skúšobný Tester", checked_by_id: "t1" },
      ]),
      items: CARDS,
      total: CARDS.length,
    });
    return render(
      <MemoryRouter>
        <UatGuidePanel appName="NEX Knowledge" byTicket={false} slug="nex-knowledge" versions={["1.3.0"]} rows={[ROW]} tester={tester} />
      </MemoryRouter>,
    );
  }

  function card(title: string) {
    return screen.getByRole("heading", { name: title }).closest("li") as HTMLElement;
  }

  it("leaves the Manažér's postponement and his records alone — takes back only its own", async () => {
    renderPanel(true);

    expect(await screen.findByRole("heading", { name: "Odložená" })).toBeInTheDocument();
    expect(within(card("Odložená")).getByText(TESTER_LEAVES_POSTPONED)).toBeInTheDocument();
    expect(within(card("Odložená")).queryByRole("checkbox")).toBeNull();
    expect(within(card("Odložená")).queryByRole("button", { name: "Nefunguje" })).toBeNull();
    expect(within(card("Cudzia chyba")).queryByRole("button", { name: "Zrušiť záznam" })).toBeNull();
    expect(within(card("Moja chyba")).getByRole("button", { name: "Zrušiť záznam" })).toBeInTheDocument();
    expect(within(card("Cudzie vyskúšané")).getByRole("checkbox", { name: "Vyskúšané" })).toBeDisabled();
    expect(within(card("Moje vyskúšané")).getByRole("checkbox", { name: "Vyskúšané" })).toBeEnabled();
  });

  // DEV-839: a change fixed after „Nefunguje“ is found working again — the server lets a tester record it over its
  // own record and over the Manažér's, so the card offers it.
  it("finds a fixed change working over a record that does not work — its own and the Manažér's", async () => {
    deploy.setUatCheck.mockResolvedValue(progress([{ item: "Cudzia chyba", status: "tested" }]));
    renderPanel(true);

    expect(await screen.findByRole("heading", { name: "Moja chyba" })).toBeInTheDocument();
    for (const title of ["Moja chyba", "Cudzia chyba"]) {
      const box = within(card(title)).getByRole("checkbox", { name: "Vyskúšané" });
      expect(box).not.toBeChecked();
      expect(box).toBeEnabled();
      expect(within(card(title)).getByRole("button", { name: "Pripraviť tiket" })).toBeInTheDocument();
    }
    fireEvent.click(within(card("Cudzia chyba")).getByRole("checkbox", { name: "Vyskúšané" }));

    await waitFor(() =>
      expect(deploy.setUatCheck).toHaveBeenCalledWith("c1", {
        version_number: "1.3.0",
        item: "Cudzia chyba",
        status: "tested",
        note: null,
      }),
    );
  });

  it("the Manažér's guide is as it was", async () => {
    signIn(MANAZER);
    renderPanel(false);

    expect(await screen.findByRole("heading", { name: "Odložená" })).toBeInTheDocument();
    expect(screen.queryByText(TESTER_LEAVES_POSTPONED)).toBeNull();
    expect(within(card("Odložená")).getByRole("checkbox", { name: "Vyskúšané" })).toBeEnabled();
    expect(within(card("Cudzia chyba")).getByRole("button", { name: "Zrušiť záznam" })).toBeInTheDocument();
    expect(within(card("Cudzie vyskúšané")).getByRole("checkbox", { name: "Vyskúšané" })).toBeEnabled();
  });
});

// ── the switch in Settings ──────────────────────────────────────────────────────────────────────────────────────────

describe("the admin's switch per account", () => {
  const ADMIN = { id: "u1", username: "admin", name: "Správca", on: false, why_not: "Konto admin nemôže byť tester." };
  const DEDO = { id: "u2", username: "dedo", name: null, on: false, why_not: null };

  it("says why an account cannot be a tester and switches one that can", async () => {
    users.listUatTestersApi.mockResolvedValue([ADMIN, DEDO]);
    users.setUatTesterApi.mockResolvedValue({ ...DEDO, on: true });
    render(<UatTesterPanel />);

    const admin = await screen.findByRole("checkbox", { name: "UAT tester — konto admin" });
    expect(admin).toBeDisabled();
    expect(screen.getByText(ADMIN.why_not)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "UAT tester — konto dedo" }));

    expect(users.setUatTesterApi).toHaveBeenCalledWith("u2", true);
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "UAT tester — konto dedo" })).toBeChecked());
  });

  it("a tester is always switched off, whatever would keep it from being one", async () => {
    users.listUatTestersApi.mockResolvedValue([{ ...DEDO, on: true, why_not: "Konto vlastní projekty." }]);
    render(<UatTesterPanel />);

    expect(await screen.findByRole("checkbox", { name: "UAT tester — konto dedo" })).toBeEnabled();
  });
});
