/**
 * NewVersionPage — a failure on the founding screen must be SEEN.
 *
 * The dirty-tree guard ("Uložiť ich" / "Zahodiť") and the nex-shared upgrade all ran through empty
 * catch blocks: a rejected commit flipped the button back and left the same warning card standing,
 * with nothing said, and an upgrade whose pin could not be committed dismissed the prompt and
 * reported the library up to date while the tree it had just dirtied went unnoticed. These tests
 * pin the honest behaviour — every failure renders, and the guard re-checks the tree for real.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "@testing-library/jest-dom/vitest";

import { ApiError } from "@/services/api";
import type { PlaneTicket } from "@/services/api/planeTickets";
import type { AppKitStatus, GitStatus, NexsharedStatus } from "@/services/api/projects";
import type { ProjectRead } from "@/types";

// ── Hoisted mocks ─────────────────────────────────────────────────────────────

const {
  navigateMock,
  listProjectsApiMock,
  getNexsharedStatusApiMock,
  upgradeNexsharedApiMock,
  getAppKitStatusApiMock,
  upgradeAppKitApiMock,
  getAppTemplateConversionApiMock,
  convertToAppTemplateApiMock,
  getGitStatusApiMock,
  commitGitApiMock,
  discardGitApiMock,
  listVersionsMock,
  createVersionMock,
  writeZadanieMock,
  updateVersionMock,
  peekZadanieOnDiskMock,
  postPipelineActionApiMock,
  getNextVersionNumberApiMock,
  getUpgradeBriefApiMock,
  foundFastFixApiMock,
  listPlaneTicketsMock,
  searchMock,
} = vi.hoisted(() => ({
  listPlaneTicketsMock: vi.fn(),
  navigateMock: vi.fn(),
  foundFastFixApiMock: vi.fn(),
  searchMock: { value: "" },
  listProjectsApiMock: vi.fn(),
  getNexsharedStatusApiMock: vi.fn(),
  upgradeNexsharedApiMock: vi.fn(),
  getAppKitStatusApiMock: vi.fn(),
  upgradeAppKitApiMock: vi.fn(),
  getAppTemplateConversionApiMock: vi.fn(),
  convertToAppTemplateApiMock: vi.fn(),
  getGitStatusApiMock: vi.fn(),
  commitGitApiMock: vi.fn(),
  discardGitApiMock: vi.fn(),
  listVersionsMock: vi.fn(),
  createVersionMock: vi.fn(),
  writeZadanieMock: vi.fn(),
  updateVersionMock: vi.fn(),
  peekZadanieOnDiskMock: vi.fn(),
  postPipelineActionApiMock: vi.fn(),
  getNextVersionNumberApiMock: vi.fn(),
  getUpgradeBriefApiMock: vi.fn(),
}));

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return {
    ...actual,
    useNavigate: () => navigateMock,
    useParams: () => ({ slug: "demo" }),
    // DEV-492: the page reads `?rychla-oprava=1`; rendered without a router here.
    useSearchParams: () => [new URLSearchParams(searchMock.value), vi.fn()],
  };
});

vi.mock("@/services/api/projects", () => ({
  listProjectsApi: listProjectsApiMock,
  getNexsharedStatusApi: getNexsharedStatusApiMock,
  upgradeNexsharedApi: upgradeNexsharedApiMock,
  getAppKitStatusApi: getAppKitStatusApiMock,
  upgradeAppKitApi: upgradeAppKitApiMock,
  getAppTemplateConversionApi: getAppTemplateConversionApiMock,
  convertToAppTemplateApi: convertToAppTemplateApiMock,
  getGitStatusApi: getGitStatusApiMock,
  commitGitApi: commitGitApiMock,
  discardGitApi: discardGitApiMock,
  getUpgradeBriefApi: getUpgradeBriefApiMock,
}));
vi.mock("@/services/api/versions", () => ({
  listVersions: listVersionsMock,
  createVersion: createVersionMock,
  writeZadanie: writeZadanieMock,
  updateVersion: updateVersionMock,
  peekZadanieOnDisk: peekZadanieOnDiskMock,
  getNextVersionNumberApi: getNextVersionNumberApiMock,
  foundFastFixApi: foundFastFixApiMock,
}));
vi.mock("@/services/api/pipeline", () => ({ postPipelineActionApi: postPipelineActionApiMock }));
// DEV-1109: the open tickets of the project, from the source of the „Plane tikety“ tab.
vi.mock("@/services/api/planeTickets", () => ({ listProjectPlaneTicketsApi: listPlaneTicketsMock }));
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: Record<string, unknown>) => unknown) =>
    selector({ setSelectedProject: vi.fn(), setSelectedVersion: vi.fn() }),
}));

// ── Fixtures ───────────────────────────────────────────────────────────────────

const project: ProjectRead = {
  id: "p1",
  name: "Demo",
  slug: "demo",
  type: "standard",
  auth_mode: "password",
  description: "",
  status: "active",
  backend_port: null,
  frontend_port: null,
  db_port: null,
  repo_url: null,
  source_path: "/opt/projects/demo",
  kb_path: null,
  guardian_enabled: false,
  setup_warnings: [],
  custom_development_enabled: false,
  created_by: "u1",
  owner_id: null,
  created_at: "2026-06-01T00:00:00Z",
  updated_at: "2026-06-01T00:00:00Z",
  has_prod_deploy: false,
};

const dirtyTree: GitStatus = {
  clean: false,
  dirty_count: 2,
  files: [
    { code: " M", path: "backend/api/routes/projects.py" },
    { code: "??", path: "docs/notes.md" },
  ],
  truncated: false,
};
const cleanTree: GitStatus = { clean: true, dirty_count: 0, files: [], truncated: false };

/** Verzia tak, ako ju engine naozaj vracia — mock, ktorý je chudobnejší, meria sám seba. */
const version = {
  id: "v1",
  project_id: "p1",
  version_number: "0.1.0", // to isté číslo, aké formulár pri prázdnom zozname navrhne
  name: null as string | null,
  status: "planned" as const,
  description: null,
  target_date: null,
  release_date: null,
  created_at: "2026-09-09T00:00:00Z",
  updated_at: "2026-09-09T00:00:00Z",
};

const behindNexshared: NexsharedStatus = {
  current: "0.18.0",
  latest: "0.19.0",
  behind: 1,
  up_to_date: false,
  changelog: [{ version: "0.19.0", body: "Nové tokeny.", changes_behavior: "unknown", technical: "Nové tokeny." }],
  frontends: [{ directory: "frontend", label: "Aplikácia", current: "0.18.0" }],
};

beforeEach(() => {
  vi.clearAllMocks();
  searchMock.value = "";
  window.localStorage.clear(); // DEV-32: the Zadanie keeps a draft — one test must not leave it for the next
  listProjectsApiMock.mockResolvedValue({ items: [project], total: 1, skip: 0, limit: 100 });
  listVersionsMock.mockResolvedValue([]);
  getNexsharedStatusApiMock.mockResolvedValue({ ...behindNexshared, behind: 0, up_to_date: true, changelog: [] });
  getGitStatusApiMock.mockResolvedValue(cleanTree);
  // DEV-254: no conversion offer unless a test asks for one — the card stays out of every other test.
  getAppTemplateConversionApiMock.mockRejectedValue(new Error("bez ponuky"));
  commitGitApiMock.mockResolvedValue({ ok: true });
  discardGitApiMock.mockResolvedValue({ ok: true });
  // Nahliadnutie na disk je súčasťou zakladania — predvolene tam nič nie je (bežný prípad).
  peekZadanieOnDiskMock.mockResolvedValue({ content: "", relative_path: "" });
  // DEV-149: the number comes from the cockpit — for an empty project that is 0.1.0.
  getNextVersionNumberApiMock.mockResolvedValue({ version_number: "0.1.0" });
  // DEV-440: no upgrade since the previous version unless a test brings one — the box stays empty.
  getUpgradeBriefApiMock.mockResolvedValue({ text: null });
  // DEV-1109: no open ticket unless a test brings one.
  listPlaneTicketsMock.mockResolvedValue(planeAnswer([]));
});

function planeTicket(n: number, over: Partial<PlaneTicket> = {}): PlaneTicket {
  return {
    issue_id: `x${n}`,
    identifier: `DEV-${n}`,
    title: `Tiket ${n}`,
    state: "Todo",
    closed: false,
    doer: null,
    url: `http://plane.test/${n}`,
    text: "",
    fix_version: null,
    in_version: null,
    ...over,
  };
}

function planeAnswer(tickets: PlaneTicket[]) {
  return { project_id: "p1", project_name: "Demo", module: "Demo", tickets, open_versions: [] };
}

async function renderPage() {
  const NewVersionPage = (await import("@/pages/NewVersionPage")).default;
  render(<NewVersionPage />);
}

describe("NewVersionPage — dirty-tree guard reports its failures", () => {
  it('says why "Uložiť ich" failed instead of silently re-showing the guard', async () => {
    getGitStatusApiMock.mockResolvedValue(dirtyTree);
    // What the container actually answers when the project's own pre-commit hook cannot run there.
    commitGitApiMock.mockRejectedValue(new ApiError(400, "Commit zlyhal: pre-commit hook (ruff) not found"));

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /uložiť ich/i }));

    expect(await screen.findByText(/Uloženie zmien zlyhalo/i)).toBeInTheDocument();
    // The raw backend reason stays available behind the "Technický detail" disclosure.
    expect(screen.getByText(/pre-commit hook \(ruff\) not found/i)).toBeInTheDocument();
    // The guard stays up (the tree is still dirty) and founding stays blocked.
    expect(screen.getByRole("button", { name: /uložiť ich/i })).toBeEnabled();
    expect(screen.getByRole("button", { name: /uložiť zadanie/i })).toBeDisabled();
  });

  it('says why "Zahodiť" failed', async () => {
    getGitStatusApiMock.mockResolvedValue(dirtyTree);
    discardGitApiMock.mockRejectedValue(new ApiError(400, "Zahodenie zmien zlyhalo"));

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /^zahodiť$/i }));
    await userEvent.click(screen.getByRole("button", { name: /naozaj zahodiť/i }));

    expect(await screen.findByText(/Zahodenie zmien zlyhalo — /i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /uložiť zadanie/i })).toBeDisabled();
  });

  it("clears the guard when the commit really succeeds", async () => {
    getGitStatusApiMock.mockResolvedValueOnce(dirtyTree).mockResolvedValue(cleanTree);

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /uložiť ich/i }));

    await waitFor(() => expect(screen.queryByRole("button", { name: /uložiť ich/i })).not.toBeInTheDocument());
    expect(screen.queryByText(/zlyhalo/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /uložiť zadanie/i })).toBeEnabled();
  });

  it("does not pretend the tree is clean when the preflight itself fails", async () => {
    getGitStatusApiMock.mockRejectedValue(new ApiError(500, "git unavailable"));

    await renderPage();

    expect(await screen.findByText(/Overenie neuložených zmien projektu zlyhalo/i)).toBeInTheDocument();
  });
});

describe("NewVersionPage — nex-shared upgrade tells the truth about committed", () => {
  beforeEach(() => {
    getNexsharedStatusApiMock.mockResolvedValue(behindNexshared);
  });

  it("reports a written-but-unsaved pin and re-checks the tree instead of claiming up to date", async () => {
    upgradeNexsharedApiMock.mockResolvedValue({ upgraded: true, target_version: "0.19.0", committed: false });
    // The upgrade dirties the tree: the pin was rewritten but never committed.
    getGitStatusApiMock.mockResolvedValueOnce(cleanTree).mockResolvedValue(dirtyTree);

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.19\.0/i }));

    expect(await screen.findByText(/nepodarilo sa ho uložiť/i)).toBeInTheDocument();
    // The guard re-evaluated against reality: the now-dirty tree blocks founding again.
    await waitFor(() => expect(getGitStatusApiMock).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("button", { name: /uložiť ich/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /uložiť zadanie/i })).toBeDisabled();
  });

  it("drops the unsaved-pin note once the tree is committed (the commit saved the pin)", async () => {
    upgradeNexsharedApiMock.mockResolvedValue({ upgraded: true, target_version: "0.19.0", committed: false });
    getGitStatusApiMock.mockResolvedValueOnce(cleanTree).mockResolvedValueOnce(dirtyTree).mockResolvedValue(cleanTree);

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.19\.0/i }));
    expect(await screen.findByText(/nepodarilo sa ho uložiť/i)).toBeInTheDocument();

    await userEvent.click(await screen.findByRole("button", { name: /uložiť ich/i }));

    await waitFor(() => expect(screen.queryByText(/nepodarilo sa ho uložiť/i)).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: /uložiť zadanie/i })).toBeEnabled();
  });

  it("dismisses the prompt only when the pin was really committed", async () => {
    upgradeNexsharedApiMock.mockResolvedValue({ upgraded: true, target_version: "0.19.0", committed: true });

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.19\.0/i }));

    await waitFor(() => expect(screen.queryByText(/K dispozícii je novší nex-shared/i)).not.toBeInTheDocument());
    expect(screen.queryByText(/nepodarilo sa ho uložiť/i)).not.toBeInTheDocument();
    // Even the happy path re-reads the tree — the commit could have left something behind.
    await waitFor(() => expect(getGitStatusApiMock).toHaveBeenCalledTimes(2));
  });

  it("renders a rejected upgrade instead of swallowing it", async () => {
    upgradeNexsharedApiMock.mockRejectedValue(new ApiError(400, "chýba nex-shared pin"));

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.19\.0/i }));

    expect(await screen.findByText(/Povýšenie nex-shared na v0\.19\.0 zlyhalo/i)).toBeInTheDocument();
    // Still offered — the Manažér can retry or stay.
    expect(screen.getByRole("button", { name: /povýšiť na v0\.19\.0/i })).toBeEnabled();
  });
});

describe("NewVersionPage — nex-app-kit of a project on an app template (DEV-253)", () => {
  const behindKit: AppKitStatus = {
    current: "0.3.0",
    latest: "0.4.0",
    behind: 1,
    up_to_date: false,
    changelog: [{ version: "0.4.0", body: "Nová záložka v Nastaveniach.", changes_behavior: "unknown", technical: "Nová záložka v Nastaveniach." }],
    parts: [
      { name: "frontend", label: "Rám (frontend)", current: "0.3.0" },
      { name: "server", label: "Server", current: "0.3.0" },
    ],
    languages_known: [],
    languages_from: { sk: "0.14.1", hu: "0.14.1", en: "0.15.0" },
  };
  const onTemplate = { ...project, template: "nsv-standard" };

  beforeEach(() => {
    listProjectsApiMock.mockResolvedValue({ items: [onTemplate], total: 1, skip: 0, limit: 100 });
    getAppKitStatusApiMock.mockResolvedValue(behindKit);
  });

  it("offers the newest kit with both sides and what it brings, and moves it on the click", async () => {
    upgradeAppKitApiMock.mockResolvedValue({ upgraded: true, target_version: "0.4.0", committed: true });

    await renderPage();

    expect(await screen.findByText("K dispozícii je novšia šablóna aplikácie")).toBeInTheDocument();
    expect(screen.getByText("Rám (frontend)")).toBeInTheDocument();
    expect(screen.getByText("Server")).toBeInTheDocument();
    expect(screen.getByText("Povýšenie zmení oba naraz.")).toBeInTheDocument();
    expect(screen.getByText("Nová záložka v Nastaveniach.")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /povýšiť na v0\.4\.0/i }));

    expect(upgradeAppKitApiMock).toHaveBeenCalledWith("p1", "0.4.0");
    await waitFor(() =>
      expect(screen.queryByText("K dispozícii je novšia šablóna aplikácie")).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(getGitStatusApiMock).toHaveBeenCalledTimes(2));
  });

  it("says a failed kit upgrade in its own words and keeps the offer", async () => {
    upgradeAppKitApiMock.mockRejectedValue(new ApiError(400, "Rám ani server sa nezmenili."));

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.4\.0/i }));

    expect(await screen.findByText(/Povýšenie šablóny aplikácie na v0\.4\.0 zlyhalo/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /povýšiť na v0\.4\.0/i })).toBeEnabled();
  });

  it("drops the note of a written-but-unsaved kit once the tree is committed", async () => {
    upgradeAppKitApiMock.mockResolvedValue({ upgraded: true, target_version: "0.4.0", committed: false });
    getGitStatusApiMock.mockResolvedValueOnce(cleanTree).mockResolvedValueOnce(dirtyTree).mockResolvedValue(cleanTree);

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.4\.0/i }));
    expect(await screen.findByText(/nepodarilo sa ho uložiť/i)).toBeInTheDocument();

    await userEvent.click(await screen.findByRole("button", { name: /uložiť ich/i }));

    await waitFor(() => expect(screen.queryByText(/nepodarilo sa ho uložiť/i)).not.toBeInTheDocument());
  });

  it("„Ostať“ keeps the kit and hides the offer", async () => {
    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Ostať na v0.3.0" }));

    expect(screen.queryByText("K dispozícii je novšia šablóna aplikácie")).not.toBeInTheDocument();
    expect(upgradeAppKitApiMock).not.toHaveBeenCalled();
  });

  it("shows the kit's offer before nex-shared's when both are behind", async () => {
    getNexsharedStatusApiMock.mockResolvedValue(behindNexshared);

    await renderPage();

    const kitTitle = await screen.findByText("K dispozícii je novšia šablóna aplikácie");
    const nexTitle = await screen.findByText("K dispozícii je novší nex-shared");
    expect(kitTitle.compareDocumentPosition(nexTitle) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("a project without a template is not asked about the kit at all", async () => {
    listProjectsApiMock.mockResolvedValue({ items: [project], total: 1, skip: 0, limit: 100 });

    await renderPage();
    await waitFor(() => expect(getNexsharedStatusApiMock).toHaveBeenCalled());

    expect(getAppKitStatusApiMock).not.toHaveBeenCalled();
    expect(screen.queryByText("K dispozícii je novšia šablóna aplikácie")).not.toBeInTheDocument();
  });
});

describe("NewVersionPage — a project built without a template is offered the conversion (DEV-254)", () => {
  const template = {
    id: "nsv-standard",
    label: "NSV štandard",
    description: "Ľavý panel, prihlásenie, Nastavenia a server ako v NSV — agent stavia len obrazovky aplikácie.",
  };
  const offer = { available: true, reason: null, templates: [template], default_template: "nsv-standard" };
  const card = () => screen.queryByText("Previesť projekt na šablónu aplikácie");

  it("converts on the click, says what happened and re-reads the kit, nex-shared and the tree", async () => {
    getAppTemplateConversionApiMock.mockResolvedValue(offer);
    convertToAppTemplateApiMock.mockResolvedValue({ template: "nsv-standard", kit_version: "0.3.0" });
    getAppKitStatusApiMock.mockResolvedValue({ current: "0.3.0", latest: "0.3.0", behind: 0, up_to_date: true });

    await renderPage();
    expect(await screen.findByText("Previesť projekt na šablónu aplikácie")).toBeInTheDocument();
    expect(screen.getByText(/Ľavý panel, prihlásenie, Nastavenia a server ako v NSV/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: /Aplikácia používa AI agentov/ }));
    await userEvent.click(screen.getByRole("button", { name: "Previesť na NSV štandard" }));

    expect(convertToAppTemplateApiMock).toHaveBeenCalledWith("p1", "nsv-standard", true);
    expect(await screen.findByText(/Projekt je na šablóne aplikácie \(nex-app-kit v0\.3\.0\)/)).toBeInTheDocument();
    expect(card()).not.toBeInTheDocument();
    await waitFor(() => expect(getAppKitStatusApiMock).toHaveBeenCalledWith("p1"));
    expect(getNexsharedStatusApiMock).toHaveBeenCalledTimes(2);
    await waitFor(() => expect(getGitStatusApiMock).toHaveBeenCalledTimes(2));
  });

  it("says which packages the conversion raised for the template (DEV-504)", async () => {
    getAppTemplateConversionApiMock.mockResolvedValue(offer);
    convertToAppTemplateApiMock.mockResolvedValue({
      template: "nsv-standard",
      kit_version: "0.19.1",
      raised_packages: ["react-router-dom ^6.28.0 → ^7.1.0"],
    });
    getAppKitStatusApiMock.mockResolvedValue({ current: "0.19.1", latest: "0.19.1", behind: 0, up_to_date: true });

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Previesť na NSV štandard" }));

    expect(
      await screen.findByText(
        "Projekt je na šablóne aplikácie (nex-app-kit v0.19.1). Obrazovky do rámu šablóny presunie Staviteľ v tejto " +
          "verzii — Príprava to dostane ako riadnu položku rozsahu. NEX Studio Visual pri prevode zdvihlo balíky, ktoré šablóna " +
          "potrebuje: react-router-dom ^6.28.0 → ^7.1.0 — kód im prispôsobí Staviteľ v tejto verzii.",
      ),
    ).toBeInTheDocument();
  });

  it("is greyed out with the reason when the cockpit cannot convert now", async () => {
    getAppTemplateConversionApiMock.mockResolvedValue({
      ...offer,
      available: false,
      reason: "Projekt má rozpracovanú verziu 0.1.0 — prevod počká, kým ju dokončíš.",
    });

    await renderPage();

    expect(
      await screen.findByText("Teraz sa nedá: Projekt má rozpracovanú verziu 0.1.0 — prevod počká, kým ju dokončíš."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previesť na NSV štandard" })).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: /Aplikácia používa AI agentov/ })).toBeDisabled();
  });

  it("says a failed conversion and keeps the offer", async () => {
    getAppTemplateConversionApiMock.mockResolvedValue(offer);
    convertToAppTemplateApiMock.mockRejectedValue(new ApiError(500, "Prevod na šablónu sa nepodarilo zapísať do gitu."));

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Previesť na NSV štandard" }));

    expect(await screen.findByText(/Prevod na šablónu aplikácie zlyhal/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previesť na NSV štandard" })).toBeEnabled();
  });

  it("waits behind the guard while the tree has unsaved changes", async () => {
    getAppTemplateConversionApiMock.mockResolvedValue(offer);
    getGitStatusApiMock.mockResolvedValue(dirtyTree);

    await renderPage();
    expect(await screen.findByRole("button", { name: /uložiť ich/i })).toBeInTheDocument();

    // A card on screen asks for its offer at once — no question means no card, not a card still loading.
    expect(getAppTemplateConversionApiMock).not.toHaveBeenCalled();
    expect(card()).not.toBeInTheDocument();
  });

  it("„Teraz nie“ hides the offer and converts nothing", async () => {
    getAppTemplateConversionApiMock.mockResolvedValue(offer);

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Teraz nie" }));

    expect(card()).not.toBeInTheDocument();
    expect(convertToAppTemplateApiMock).not.toHaveBeenCalled();
  });

  it.each([
    ["on a template", { template: "nsv-standard" }],
    ["a Web project", { type: "web" as const }],
  ])("a project %s is not asked about the conversion", async (_what, changes) => {
    getAppTemplateConversionApiMock.mockResolvedValue(offer);
    getAppKitStatusApiMock.mockResolvedValue({ current: "0.3.0", latest: "0.3.0", behind: 0, up_to_date: true });
    listProjectsApiMock.mockResolvedValue({ items: [{ ...project, ...changes }], total: 1, skip: 0, limit: 100 });

    await renderPage();
    // The page stands with its project (its name in the header) — a card would have asked for its offer by now.
    expect(await screen.findByText("Demo")).toBeInTheDocument();
    expect(screen.queryByText("Nepodarilo sa načítať projekt.")).not.toBeInTheDocument();

    expect(getAppTemplateConversionApiMock).not.toHaveBeenCalled();
    expect(card()).not.toBeInTheDocument();
  });
});

describe("NewVersionPage — existujúce zadanie sa neprepíše ticho (ICCINT-71)", () => {
  it("ukáže, čo v súbore je, namiesto všeobecnej hlášky o zlyhaní", async () => {
    // Mock musí vrátiť to, čo engine naozaj vracia — inak formulár nemá s čím porovnať
    // prepísanú hlavičku (ICCINT-91) a test meria tvar mocku, nie správanie stránky.
    // ⚠️ Mock musí vrátiť to, čo do zakladania naozaj išlo. Keby vrátil hlavičku, akú formulár nikdy
    // neposlal, druhý pokus by ju „opravoval" a test by meral tvar mocku, nie správanie stránky.
    createVersionMock.mockResolvedValue({ ...version, id: "v-1", description: "Jedna veta." });
    writeZadanieMock.mockRejectedValue(
      new ApiError(409, "conflict", {
        detail: {
          message: "Pre túto verziu už zadanie existuje (71 riadkov).",
          existing: "# Zákaznícka špecifikácia\n\nSedemdesiat riadkov práce.",
        },
      }),
    );

    await renderPage();
    await userEvent.type(await screen.findByPlaceholderText(/Opíš, čo má verzia priniesť/i), "Jedna veta.");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));

    // Obsah, nie veta o obsahu. Manažér stratil 71 riadkov práve preto, že videl prázdne pole.
    // DEV-40: pri zrážke ponúka voľby panel konfliktu (Nahradiť / Doplniť / Prevziať text z disku do poľa).
    expect(await screen.findByText(/Sedemdesiat riadkov práce/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Prevziať text z disku do poľa" })).toBeInTheDocument();
  });

  it("druhý pokus verziu nezakladá znova — inak sa formulár zasekne", async () => {
    // Mock musí vrátiť to, čo engine naozaj vracia — inak formulár nemá s čím porovnať
    // prepísanú hlavičku (ICCINT-91) a test meria tvar mocku, nie správanie stránky.
    // ⚠️ Mock musí vrátiť to, čo do zakladania naozaj išlo. Keby vrátil hlavičku, akú formulár nikdy
    // neposlal, druhý pokus by ju „opravoval" a test by meral tvar mocku, nie správanie stránky.
    createVersionMock.mockResolvedValue({ ...version, id: "v-1", description: "Jedna veta." });
    writeZadanieMock.mockRejectedValue(
      new ApiError(409, "conflict", {
        detail: { message: "Už existuje.", existing: "# Obsah\n" },
      }),
    );

    await renderPage();
    await userEvent.type(await screen.findByPlaceholderText(/Opíš, čo má verzia priniesť/i), "Jedna veta.");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));
    await screen.findByRole("button", { name: "Prevziať text z disku do poľa" });

    // Verzia vzniká PRED zápisom Zadania. Bez pamäte by druhý pokus padol na „verzia už existuje"
    // a Manažér by sa z formulára nedostal — zmerané na 0.2.0 dňa 07.09.2026.
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));

    await waitFor(() => expect(writeZadanieMock).toHaveBeenCalledTimes(2));
    expect(createVersionMock).toHaveBeenCalledTimes(1);
  });
});

/**
 * ICCINT-90 / ICCINT-91 — zakladanie verzie nesmie nič zatajiť ani ticho zahodiť.
 *
 * Oba nálezy pochádzajú z jedného sedenia (NEX Manager 1.1.0, 09.09.2026) a oba majú tú istú povahu:
 * obrazovka sa tvárila, že je všetko v poriadku, hoci nebolo. Raz mlčala o zadaní, ktoré už na disku
 * ležalo; druhýkrát prijala text do polí, ktoré sa už nikam neposielali.
 */
describe("NewVersionPage — pripravené zadanie a úpravy hlavičky", () => {
  it("ukáže pripravené zadanie UŽ pri zakladaní, nie až po zrážke (ICCINT-90)", async () => {
    peekZadanieOnDiskMock.mockResolvedValue({
      content: "Sedem strán rozmyslenej práce.",
      relative_path: "docs/specs/versions/v0.1.0/customer-requirements.md",
    });

    await renderPage();

    expect(await screen.findByText(/už na disku pripravené zadanie leží/i)).toBeInTheDocument();
    expect(screen.getByText("Sedem strán rozmyslenej práce.")).toBeInTheDocument();
    // ⚠️ Iba ukazuje. Keby si do poľa siahlo samo, prepísalo by rozpísaný text Manažéra.
    expect(screen.getByPlaceholderText(/Opíš, čo má verzia priniesť/i)).toHaveValue("");
    // A nič sa nezakladalo — nahliadnutie je otázka, nie zásah.
    expect(createVersionMock).not.toHaveBeenCalled();
  });

  it("nezakričí o zadaní, keď na disku pre toto číslo verzie nič nie je", async () => {
    await renderPage();
    await waitFor(() => expect(peekZadanieOnDiskMock).toHaveBeenCalled());

    expect(screen.queryByText(/pripravené zadanie leží/i)).not.toBeInTheDocument();
  });

  it("po prvom neúspechu uloží prepísaný názov, nie ten pôvodný (ICCINT-91)", async () => {
    createVersionMock.mockResolvedValue({ ...version, name: "Inštalovateľná aplikácia", description: "Moje zadanie." });
    // Prvé uloženie odmietne poistka proti prepísaniu — verzia však už vznikla.
    writeZadanieMock.mockRejectedValueOnce(
      new ApiError(409, "conflict", {
        detail: { existing: "Text na disku.", message: "Pre túto verziu už zadanie existuje." },
      }),
    );
    updateVersionMock.mockImplementation((_id: string, data: Record<string, unknown>) =>
      Promise.resolve({ ...version, ...data }),
    );
    writeZadanieMock.mockResolvedValue({ relative_path: "x", status: "saved" });

    await renderPage();
    await userEvent.type(await screen.findByPlaceholderText(/napr. platobný modul/i), "Inštalovateľná aplikácia");
    await userEvent.type(screen.getByPlaceholderText(/Opíš, čo má verzia priniesť/i), "Moje zadanie.");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));
    expect(await screen.findByRole("button", { name: "Prevziať text z disku do poľa" })).toBeInTheDocument();

    // Director prepíše názov a uloží znova — presne to, čo sa 09.09.2026 ticho stratilo.
    const nazov = screen.getByPlaceholderText(/napr. platobný modul/i);
    await userEvent.clear(nazov);
    await userEvent.type(nazov, "Inštalovateľná aplikácia PWA");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));

    await waitFor(() => expect(updateVersionMock).toHaveBeenCalled());
    expect(updateVersionMock).toHaveBeenCalledWith("v1", expect.objectContaining({ name: "Inštalovateľná aplikácia PWA" }));
    // A verzia sa nezakladá druhýkrát — na to je pamäť z ICCINT-71.
    expect(createVersionMock).toHaveBeenCalledTimes(1);
  });

  it("nezaťažuje engine úpravou, keď sa v hlavičke nič nezmenilo", async () => {
    // Verzia sa vracia presne s tým, čo do nej pri zakladaní išlo — takže druhý pokus nemá čo meniť.
    createVersionMock.mockResolvedValue({ ...version, description: "Moje zadanie." });
    writeZadanieMock.mockRejectedValueOnce(
      new ApiError(409, "conflict", {
        detail: { existing: "Text na disku.", message: "Pre túto verziu už zadanie existuje." },
      }),
    );
    writeZadanieMock.mockResolvedValue({ relative_path: "x", status: "saved" });

    await renderPage();
    await userEvent.type(await screen.findByPlaceholderText(/Opíš, čo má verzia priniesť/i), "Moje zadanie.");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));
    expect(await screen.findByRole("button", { name: "Prevziať text z disku do poľa" })).toBeInTheDocument();

    // Druhý pokus bez jediného doteku do hlavičky.
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));

    await waitFor(() => expect(writeZadanieMock).toHaveBeenCalledTimes(2));
    expect(updateVersionMock).not.toHaveBeenCalled();
  });
});

/**
 * DEV-40 — a clash at saving offers the same three choices as the version page, and an edit of text taken over
 * from the disk is saved. 09.10.2026: after „Prevziať toto zadanie do poľa" any edit was refused again — the
 * engine compared with the disk and the page never said it had started from that very text.
 */
describe("NewVersionPage — zrážka pri ukladaní ponúkne Nahradiť / Doplniť / Prevziať (DEV-40)", () => {
  const NA_DISKU = "# Zadanie na disku\n\nPôvodný text.";
  const zrazka = () =>
    new ApiError(409, "conflict", { detail: { message: "Pre túto verziu už zadanie existuje.", existing: NA_DISKU } });

  async function ulozAZrazka() {
    createVersionMock.mockResolvedValue({ ...version, id: "v-1", description: "Jedna veta." });
    writeZadanieMock.mockRejectedValueOnce(zrazka()).mockResolvedValue({ relative_path: "x.md", status: "saved" });
    await renderPage();
    await userEvent.type(await screen.findByPlaceholderText(/Opíš, čo má verzia priniesť/i), "Jedna veta.");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));
    await screen.findByRole("button", { name: "Nahradiť mojím textom" });
  }

  it("ukáže text z disku a tri voľby; bez kliknutia nezapíše nič ďalšie", async () => {
    await ulozAZrazka();
    expect(screen.getByText(/Pôvodný text\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Doplniť môj text na koniec" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Prevziať text z disku do poľa" })).toBeInTheDocument();
    expect(writeZadanieMock).toHaveBeenCalledTimes(1);
  });

  it("„Nahradiť“ zapíše jeho text jeho rozhodnutím a zadanie je uložené", async () => {
    await ulozAZrazka();
    await userEvent.click(screen.getByRole("button", { name: "Nahradiť mojím textom" }));

    await waitFor(() => expect(writeZadanieMock).toHaveBeenLastCalledWith("v-1", "Jedna veta.", { replaceExisting: true }));
    expect(await screen.findByText(/Zadanie uložené pre verziu/)).toBeInTheDocument();
    expect(createVersionMock).toHaveBeenCalledTimes(1);
  });

  it("„Doplniť“ zapíše jeho text za text z disku, overený proti disku", async () => {
    await ulozAZrazka();
    await userEvent.click(screen.getByRole("button", { name: "Doplniť môj text na koniec" }));

    await waitFor(() =>
      expect(writeZadanieMock).toHaveBeenLastCalledWith("v-1", `${NA_DISKU}\n\nJedna veta.`, { basedOn: NA_DISKU }),
    );
    expect(await screen.findByText(/Zadanie uložené pre verziu/)).toBeInTheDocument();
  });

  it("prevzatý text z disku sa po úprave uloží — ako úprava toho, čo videl", async () => {
    await ulozAZrazka();
    await userEvent.click(screen.getByRole("button", { name: "Prevziať text z disku do poľa" }));
    const pole = screen.getByPlaceholderText(/Opíš, čo má verzia priniesť/i);
    expect(pole).toHaveValue(NA_DISKU);
    expect(writeZadanieMock).toHaveBeenCalledTimes(1);

    // The edited text also changes the version's description, so the page updates the version first (ICCINT-91).
    updateVersionMock.mockImplementation(async (id: string, zmeny: object) => ({ ...version, id, ...zmeny }));
    await userEvent.type(pole, " Doplnené.");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));

    await waitFor(() =>
      expect(writeZadanieMock).toHaveBeenLastCalledWith("v-1", `${NA_DISKU} Doplnené.`, { basedOn: NA_DISKU }),
    );
  });
});

describe("NewVersionPage — rozpísané zadanie prežije odchod na inú obrazovku (DEV-32)", () => {
  it("po návrate je text späť s poznámkou, že je jeho; po uložení sa zabudne", async () => {
    createVersionMock.mockResolvedValue({ ...version, id: "v-1", description: "Platby cez banku." });
    writeZadanieMock.mockResolvedValue({ relative_path: "x.md", status: "saved" });
    const NewVersionPage = (await import("@/pages/NewVersionPage")).default;

    const first = render(<NewVersionPage />);
    await userEvent.type(await screen.findByPlaceholderText(/Opíš, čo má verzia priniesť/i), "Platby cez banku.");
    first.unmount();

    render(<NewVersionPage />);
    await waitFor(() =>
      expect(screen.getByPlaceholderText(/Opíš, čo má verzia priniesť/i)).toHaveValue("Platby cez banku."),
    );
    expect(screen.getByText("Obnovený rozpísaný text — pokračuj, alebo ho prepíš.")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));
    await waitFor(() => expect(writeZadanieMock).toHaveBeenCalledWith("v-1", "Platby cez banku."));
    await waitFor(() => expect(window.localStorage.getItem(`nex.draft.zadanie-novej-verzie.${project.id}`)).toBeNull());
  });
});

describe("NewVersionPage — druh práce (DEV-50)", () => {
  it("nová verzia je predvolene zmena alebo nová práca a tak sa aj založí", async () => {
    createVersionMock.mockResolvedValue({ ...version, id: "v-1", description: "Jedna veta." });
    writeZadanieMock.mockResolvedValue({ relative_path: "x", status: "saved" });

    await renderPage();
    expect(await screen.findByRole("radio", { name: /zmena alebo nová práca/i })).toBeChecked();
    await userEvent.type(screen.getByPlaceholderText(/Opíš, čo má verzia priniesť/i), "Jedna veta.");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));

    await waitFor(() => expect(createVersionMock).toHaveBeenCalled());
    expect(createVersionMock).toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ work_kind: "change" }));
  });

  it("verzia, ktorá opravuje chybu v dodanom kóde, sa tak aj založí — neúčtuje sa", async () => {
    createVersionMock.mockResolvedValue({ ...version, id: "v-1", description: "Jedna veta." });
    writeZadanieMock.mockResolvedValue({ relative_path: "x", status: "saved" });

    await renderPage();
    await userEvent.click(await screen.findByRole("radio", { name: /oprava chyby v dodanom kóde/i }));
    await userEvent.type(screen.getByPlaceholderText(/Opíš, čo má verzia priniesť/i), "Jedna veta.");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));

    await waitFor(() => expect(createVersionMock).toHaveBeenCalled());
    expect(createVersionMock).toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ work_kind: "fix" }));
  });
});

describe("NewVersionPage — the number comes from the cockpit's one rule (DEV-149)", () => {
  it("after 1.9.0 it offers what the cockpit says, 1.10.0 — the screen no longer rolls to 2.0.0 on its own", async () => {
    listVersionsMock.mockResolvedValue([{ ...version, version_number: "1.9.0" }]);
    getNextVersionNumberApiMock.mockResolvedValue({ version_number: "1.10.0" });

    await renderPage();

    await waitFor(() => expect(screen.getByPlaceholderText("0.1.0")).toHaveValue("1.10.0"));
    expect(getNextVersionNumberApiMock).toHaveBeenCalledWith(project.id);
  });

  it("keeps a number the Manažér typed before the cockpit answered", async () => {
    let answer: (value: { version_number: string }) => void = () => {};
    getNextVersionNumberApiMock.mockReturnValue(new Promise((resolve) => (answer = resolve)));

    await renderPage();
    await waitFor(() => expect(getNextVersionNumberApiMock).toHaveBeenCalled());
    fireEvent.change(screen.getByPlaceholderText("0.1.0"), { target: { value: "3.0.0" } });
    // The cockpit's answer is processed first — a check before it would pass whatever the screen does with it.
    await act(async () => {
      answer({ version_number: "1.10.0" });
    });

    expect(screen.getByPlaceholderText("0.1.0")).toHaveValue("3.0.0");
  });
});

describe("NewVersionPage — the engine refuses founding over unsaved work (DEV-175)", () => {
  it("⚠️ a tree that got dirty after the page looked shows the guard with Uložiť / Zahodiť and blocks saving", async () => {
    createVersionMock.mockRejectedValue(
      new ApiError(409, "conflict", {
        detail: {
          message:
            "Projekt má neuložené zmeny (1). Ulož ich alebo zahoď — inak by kokpit nevedel, čo do novej verzie patrí. Verzia sa nezaložila.",
          project_id: "p1",
          unsaved_work: { clean: false, dirty_count: 1, files: [{ code: "M", path: "frontend/a.ts" }], truncated: false },
        },
      }),
    );

    await renderPage();
    await userEvent.type(await screen.findByPlaceholderText(/Opíš, čo má verzia priniesť/i), "Jedna veta.");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));

    expect(await screen.findByText("Projekt má 1 zmenu, ktorá nebola uložená")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Uložiť ju" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /uložiť zadanie/i })).toBeDisabled();
    expect(writeZadanieMock).not.toHaveBeenCalled();
  });
});


// DEV-440 — Director 20.11.2026: „keď robím len povýšenie a nič iné a schválim to tak aby som ešte nemusel niečo
// dopisovať do zadania, veď úloha je jasná“. The cockpit writes the Zadanie from the upgraded libraries' change notes.
describe("NewVersionPage — a version that only upgrades gets its Zadanie written (DEV-440)", () => {
  const WRITTEN = "# Povýšenie knižníc rámu aplikácie\n\nVerzia prináša povýšenie, ktoré Manažér prijal pri jej zakladaní.";
  const onTemplate = { ...project, template: "nsv-standard" };
  const behindKit: AppKitStatus = {
    current: "0.16.4",
    latest: "0.17.0",
    behind: 1,
    up_to_date: false,
    changelog: [{ version: "0.17.0", body: "Oko pri hesle.", changes_behavior: "unknown", technical: "Oko pri hesle." }],
    parts: [{ name: "frontend", label: "Rám (frontend)", current: "0.16.4" }],
    languages_known: [],
    languages_from: {},
  };

  beforeEach(() => {
    listProjectsApiMock.mockResolvedValue({ items: [onTemplate], total: 1, skip: 0, limit: 100 });
    getNextVersionNumberApiMock.mockResolvedValue({ version_number: "0.2.0" });
  });

  it("after the upgrade the box holds the cockpit's Zadanie, said as such", async () => {
    getAppKitStatusApiMock.mockResolvedValue(behindKit);
    upgradeAppKitApiMock.mockResolvedValue({ upgraded: true, target_version: "0.17.0", committed: true });
    getUpgradeBriefApiMock.mockResolvedValueOnce({ text: null }).mockResolvedValue({ text: WRITTEN });

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.17\.0/i }));

    await waitFor(() => expect(document.querySelector("textarea")).toHaveValue(WRITTEN));
    expect(getUpgradeBriefApiMock).toHaveBeenLastCalledWith("p1", "0.2.0");
    expect(screen.getByText(/Zadanie zostavilo NEX Studio Visual z povýšenia knižníc/)).toBeInTheDocument();
  });

  it("what the Manažér wrote is never replaced by the cockpit's text", async () => {
    getAppKitStatusApiMock.mockResolvedValue(behindKit);
    upgradeAppKitApiMock.mockResolvedValue({ upgraded: true, target_version: "0.17.0", committed: true });
    getUpgradeBriefApiMock.mockResolvedValueOnce({ text: null }).mockResolvedValue({ text: WRITTEN });

    await renderPage();
    const textarea = document.querySelector("textarea") as HTMLTextAreaElement;
    await waitFor(() => expect(getUpgradeBriefApiMock).toHaveBeenCalled());
    fireEvent.change(textarea, { target: { value: "Moje vlastné zadanie." } });
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.17\.0/i }));

    await waitFor(() => expect(getGitStatusApiMock).toHaveBeenCalledTimes(2));
    await act(async () => {});
    expect(textarea).toHaveValue("Moje vlastné zadanie.");
    expect(screen.queryByText(/Zadanie zostavilo NEX Studio Visual/)).toBeNull();
  });

  it("without an upgrade the box stays empty, as before", async () => {
    getAppKitStatusApiMock.mockResolvedValue({ ...behindKit, current: "0.17.0", behind: 0, up_to_date: true, changelog: [] });

    await renderPage();

    await waitFor(() => expect(getUpgradeBriefApiMock).toHaveBeenCalledWith("p1", "0.2.0"));
    expect(document.querySelector("textarea")).toHaveValue("");
    expect(screen.queryByText(/Zadanie zostavilo NEX Studio Visual/)).toBeNull();
  });

  it("after the template's upgrade the nex-shared offer is read again — it does not offer what came with it", async () => {
    getAppKitStatusApiMock.mockResolvedValue(behindKit);
    getNexsharedStatusApiMock
      .mockResolvedValueOnce(behindNexshared)
      .mockResolvedValue({ ...behindNexshared, current: "0.19.0", behind: 0, up_to_date: true, changelog: [] });
    upgradeAppKitApiMock.mockResolvedValue({ upgraded: true, target_version: "0.17.0", committed: true });

    await renderPage();
    expect(await screen.findByRole("button", { name: /povýšiť na v0\.19\.0/i })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /povýšiť na v0\.17\.0/i }));

    await waitFor(() => expect(screen.queryByRole("button", { name: /povýšiť na v0\.19\.0/i })).toBeNull());
    expect(upgradeNexsharedApiMock).not.toHaveBeenCalled();
  });
});

// DEV-492 — Director 22.11.2026: „Treba mať jednotný postup a to najprv verzia a potom priradzovanie tiketov.“ A fast
// fix is founded on this page like a version and waits for its tickets; nothing starts here.
describe("NewVersionPage — a fast fix is founded here and waits for its tickets (DEV-492)", () => {
  const released = { id: "v-150", version_number: "1.5.0", status: "released" };

  it("founds the fast fix with the work kind chosen and opens its page — no Zadanie, nothing started", async () => {
    listVersionsMock.mockResolvedValue([released]);
    foundFastFixApiMock.mockResolvedValue({ id: "v-fix", version_number: "1.5.1", status: "planned", fast_fix: true });
    await renderPage();

    await userEvent.click(await screen.findByLabelText("Rýchla oprava"));
    expect(screen.queryByText(/Zadanie/)).not.toBeInTheDocument();
    const found = screen.getByRole("button", { name: /Založiť rýchlu opravu/ });
    expect(found).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/Oprava chyby v dodanom kóde/));
    await userEvent.click(found);

    await waitFor(() => expect(foundFastFixApiMock).toHaveBeenCalledWith("p1", "fix", []));
    expect(navigateMock).toHaveBeenCalledWith("/projects/demo/versions/v-fix");
    expect(createVersionMock).not.toHaveBeenCalled();
    expect(postPipelineActionApiMock).not.toHaveBeenCalled();
  });

  it("arrives with „Rýchla oprava“ chosen from the deploy stopped by failed checks", async () => {
    listVersionsMock.mockResolvedValue([released]);
    searchMock.value = "rychla-oprava=1";
    await renderPage();

    expect(await screen.findByRole("button", { name: /Založiť rýchlu opravu/ })).toBeInTheDocument();
    expect(screen.getByLabelText("Rýchla oprava")).toBeChecked();
  });

  it("a project without a finished version has nothing to fix — the choice says why", async () => {
    await renderPage();

    expect(await screen.findByLabelText("Rýchla oprava")).toBeDisabled();
    expect(screen.getByText("Rýchla oprava opravuje hotovú verziu — projekt ešte žiadnu nemá.")).toBeInTheDocument();
    expect(screen.getByLabelText("Riadna verzia")).toBeChecked();
  });

  it("over unsaved work the fast fix waits behind the same guard", async () => {
    listVersionsMock.mockResolvedValue([released]);
    getGitStatusApiMock.mockResolvedValue(dirtyTree);
    await renderPage();

    await userEvent.click(await screen.findByLabelText("Rýchla oprava"));
    await userEvent.click(screen.getByLabelText(/Oprava chyby v dodanom kóde/));

    expect(screen.getByRole("button", { name: /Založiť rýchlu opravu/ })).toBeDisabled();
    expect(await screen.findByRole("button", { name: /uložiť ich/i })).toBeInTheDocument();
  });
});

// DEV-1109 — Director 30.12.2026: „Pri zakladaní novej verzie, je nepohodlné skákať z Verzie do Plane tiketov zaradiť
// tam tikety a potom naspäť do Verzie. Spravme to tak, že kokpit na obrazovke, kde zakladáme novú verziu ponúkne
// nezaradené tikety, ktoré je možné zaradiť do danej verzie“.
describe("NewVersionPage — the open tickets no version solves yet are picked where it is founded (DEV-1109)", () => {
  const released = { id: "v-150", version_number: "1.5.0", status: "released" };
  const free = planeTicket(12, { title: "Faktúra sa nespracuje", state: "Todo", doer: "Andros Dedo" });
  const PLANE_DID_NOT_MOVE = "Zmena je uložená, ale tiket DEV-12 v Plane sa neposunul: Plane neodpovedá.";
  const list = () => screen.findByRole("region", { name: "Nezaradené tikety projektu" });

  beforeEach(() => {
    listPlaneTicketsMock.mockResolvedValue(
      planeAnswer([free, planeTicket(11, { in_version: "v1.4.0" }), planeTicket(10, { fix_version: "v1.3.1" })]),
    );
    writeZadanieMock.mockResolvedValue({ relative_path: "x", status: "saved" });
  });

  it("lists every open ticket no version solves yet — its identifier, title, column and who does it", async () => {
    await renderPage();

    const offered = await list();
    expect(await within(offered).findByRole("link", { name: /DEV-12/ })).toHaveAttribute("href", "http://plane.test/12");
    expect(within(offered).getByRole("checkbox", { name: /DEV-12/ })).not.toBeChecked();
    expect(within(offered).getByText("Faktúra sa nespracuje")).toBeInTheDocument();
    expect(within(offered).getByText("Todo")).toBeInTheDocument();
    expect(within(offered).getByText("Andros Dedo")).toBeInTheDocument();
    // In a version already, or a fast fix started from it — „Plane tikety“ offers no „Zaradiť do verzie“ either.
    expect(within(offered).queryByText(/DEV-11/)).not.toBeInTheDocument();
    expect(within(offered).queryByText(/DEV-10/)).not.toBeInTheDocument();
    expect(listPlaneTicketsMock).toHaveBeenCalledWith("demo", false);
  });

  it("founds the version with the picked tickets in it and says what became of them — Plane's refusal too", async () => {
    createVersionMock.mockResolvedValue({
      ...version,
      id: "v-1",
      description: "Jedna veta.",
      tickets: [{ issue_id: "x12", identifier: "DEV-12", version_number: "0.1.0", plane_warning: PLANE_DID_NOT_MOVE }],
    });
    await renderPage();

    await userEvent.click(await screen.findByRole("checkbox", { name: /DEV-12/ }));
    await userEvent.type(screen.getByPlaceholderText(/Opíš, čo má verzia priniesť/i), "Jedna veta.");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));

    await waitFor(() =>
      expect(createVersionMock).toHaveBeenCalledWith("p1", expect.objectContaining({ ticket_ids: ["x12"] })),
    );
    expect(
      await screen.findByText(
        "Zaradené tikety: DEV-12 — Príprava ich dostane v úvodnom zadaní a po nasadení do PROD ich NEX Studio Visual uzavrie.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(PLANE_DID_NOT_MOVE)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Nezaradené tikety projektu" })).not.toBeInTheDocument();
  });

  it("a ticket not picked stays out of the version", async () => {
    createVersionMock.mockResolvedValue({ ...version, id: "v-1", description: "Jedna veta.", tickets: [] });
    await renderPage();

    await screen.findByRole("checkbox", { name: /DEV-12/ });
    await userEvent.type(screen.getByPlaceholderText(/Opíš, čo má verzia priniesť/i), "Jedna veta.");
    await userEvent.click(screen.getByRole("button", { name: /uložiť zadanie/i }));

    await waitFor(() => expect(createVersionMock).toHaveBeenCalledWith("p1", expect.objectContaining({ ticket_ids: [] })));
    expect(screen.queryByText(/Zaradené tikety/)).not.toBeInTheDocument();
  });

  it("when Plane does not answer, the list says so and the version is founded without tickets", async () => {
    listPlaneTicketsMock.mockRejectedValue(new ApiError(502, "Bad Gateway", { detail: "Plane neodpovedá." }));
    await renderPage();

    expect(await screen.findByText("Tikety z Plane sa nepodarilo načítať — Plane neodpovedá.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /uložiť zadanie/i })).toBeEnabled();
  });

  it("a fast fix takes the picked tickets as it is founded and opens its page", async () => {
    listVersionsMock.mockResolvedValue([released]);
    foundFastFixApiMock.mockResolvedValue({
      id: "v-fix",
      version_number: "1.5.1",
      status: "planned",
      fast_fix: true,
      tickets: [{ issue_id: "x12", identifier: "DEV-12", version_number: "1.5.1", plane_warning: null }],
    });
    await renderPage();

    await userEvent.click(await screen.findByLabelText("Rýchla oprava"));
    await userEvent.click(screen.getByLabelText(/Oprava chyby v dodanom kóde/));
    await userEvent.click(within(await list()).getByRole("checkbox", { name: /DEV-12/ }));
    await userEvent.click(screen.getByRole("button", { name: /Založiť rýchlu opravu/ }));

    await waitFor(() => expect(foundFastFixApiMock).toHaveBeenCalledWith("p1", "fix", ["x12"]));
    expect(navigateMock).toHaveBeenCalledWith("/projects/demo/versions/v-fix");
  });

  it("a fast fix whose ticket Plane did not move says so before its page opens", async () => {
    listVersionsMock.mockResolvedValue([released]);
    foundFastFixApiMock.mockResolvedValue({
      id: "v-fix",
      version_number: "1.5.1",
      status: "planned",
      fast_fix: true,
      tickets: [{ issue_id: "x12", identifier: "DEV-12", version_number: "1.5.1", plane_warning: PLANE_DID_NOT_MOVE }],
    });
    await renderPage();

    await userEvent.click(await screen.findByLabelText("Rýchla oprava"));
    await userEvent.click(screen.getByLabelText(/Oprava chyby v dodanom kóde/));
    await userEvent.click(within(await list()).getByRole("checkbox", { name: /DEV-12/ }));
    await userEvent.click(screen.getByRole("button", { name: /Založiť rýchlu opravu/ }));

    expect(await screen.findByText(PLANE_DID_NOT_MOVE)).toBeInTheDocument();
    expect(navigateMock).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Otvoriť rýchlu opravu" }));
    expect(navigateMock).toHaveBeenCalledWith("/projects/demo/versions/v-fix");
  });
});
