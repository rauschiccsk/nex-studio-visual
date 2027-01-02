/**
 * NewVersionPage — „Nová verzia“: the person marks the tickets, NEX Studio Visual proposes the version (DEV-1329).
 *
 * Director 01.01.2027: „Musíme otočiť pohľad. Používateľ označí čo chce urobiť a kokpit sám navrhne či to bude riadna
 * alebo rýchla oprava.“ The page shows the proposal with its reasons, founds it with one click, and a field changed needs
 * its reason. A failure on the founding screen must be SEEN: the dirty-tree guard, a Zadanie on disk (ICCINT-71,
 * ICCINT-90, DEV-40) and a founding refused over unsaved work (DEV-175) all say what happened.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "@testing-library/jest-dom/vitest";

import { SETTINGS } from "@/config/settings";
import { ApiError } from "@/services/api";
import type { PlaneTicket } from "@/services/api/planeTickets";
import type { GitStatus } from "@/services/api/projects";
import type { VersionProposalRead } from "@/services/api/versions";
import type { ProjectRead } from "@/types";

// ── Hoisted mocks ─────────────────────────────────────────────────────────────

const {
  navigateMock,
  listProjectsApiMock,
  getAppTemplateConversionApiMock,
  convertToAppTemplateApiMock,
  getGitStatusApiMock,
  commitGitApiMock,
  discardGitApiMock,
  listVersionsMock,
  peekZadanieOnDiskMock,
  proposeVersionApiMock,
  foundProposedVersionApiMock,
  postPipelineActionApiMock,
  listPlaneTicketsMock,
  searchMock,
} = vi.hoisted(() => ({
  navigateMock: vi.fn(),
  listProjectsApiMock: vi.fn(),
  getAppTemplateConversionApiMock: vi.fn(),
  convertToAppTemplateApiMock: vi.fn(),
  getGitStatusApiMock: vi.fn(),
  commitGitApiMock: vi.fn(),
  discardGitApiMock: vi.fn(),
  listVersionsMock: vi.fn(),
  peekZadanieOnDiskMock: vi.fn(),
  proposeVersionApiMock: vi.fn(),
  foundProposedVersionApiMock: vi.fn(),
  postPipelineActionApiMock: vi.fn(),
  listPlaneTicketsMock: vi.fn(),
  // DEV-1331: the address the page was opened with — the UAT page names the tickets to mark.
  searchMock: vi.fn(() => new URLSearchParams()),
}));

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return {
    ...actual,
    useNavigate: () => navigateMock,
    useParams: () => ({ slug: "demo" }),
    useSearchParams: () => [searchMock(), vi.fn()],
  };
});

vi.mock("@/services/api/projects", () => ({
  listProjectsApi: listProjectsApiMock,
  getAppTemplateConversionApi: getAppTemplateConversionApiMock,
  convertToAppTemplateApi: convertToAppTemplateApiMock,
  getGitStatusApi: getGitStatusApiMock,
  commitGitApi: commitGitApiMock,
  discardGitApi: discardGitApiMock,
}));
vi.mock("@/services/api/versions", () => ({
  listVersions: listVersionsMock,
  peekZadanieOnDisk: peekZadanieOnDiskMock,
  proposeVersionApi: proposeVersionApiMock,
  foundProposedVersionApi: foundProposedVersionApiMock,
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

/** What each kind means — as the backend says it (version_proposal.KIND_MEANINGS, DEV-1367). */
const MEANINGS = {
  fast_fix:
    "Rýchla oprava robí len označené tikety a povýšenia krátkou cestou: Príprava, Programovanie a zameraná kontrola Audítora — bez špecifikácie na schválenie, Návrhu a Vizuálu.",
  version:
    "Riadna verzia ide celou cestou: špecifikácia na schválenie, Návrh, Vizuál, Programovanie a úplné overenie Audítorom.",
};

/** The proposal for an empty project with nothing marked — as the backend answers it. */
const FIRST: VersionProposalRead = {
  kind: {
    value: "version",
    reason:
      "Projekt ešte nemá hotovú verziu, ktorú by rýchla oprava opravila. Nie je označený tiket s prácou — rýchla oprava vychádza len z tiketov.",
  },
  version_number: { value: "0.1.0", reason: "Prvá verzia projektu." },
  work_kind: { value: "change", reason: "Verzia nemá tiket s opravou dodaného kódu — je to nová práca alebo zmena, účtuje sa." },
  upgrades: [],
  notes: [],
  regular_number: { value: "0.1.0", reason: "Prvá verzia projektu." },
  fast_fix_number: null,
  meanings: MEANINGS,
};

/** NEX DualBook 01.01.2027 — one Bug Tester UAT filed, 0.9.2 finished. */
const DUALBOOK: VersionProposalRead = {
  kind: { value: "fast_fix", reason: "Všetky tikety opravujú dodaný kód." },
  version_number: { value: "0.9.3", reason: "Rýchla oprava dostane ďalšie opravné číslo po poslednej hotovej verzii 0.9.2." },
  work_kind: { value: "fix", reason: "Všetky tikety opravujú chybu v dodanom kóde — neúčtuje sa." },
  upgrades: [],
  notes: [],
  regular_number: { value: "0.10.0", reason: "Riadna verzia zvýši stredné číslo po najvyššej verzii projektu 0.9.2." },
  fast_fix_number: { value: "0.9.3", reason: "Rýchla oprava dostane ďalšie opravné číslo po poslednej hotovej verzii 0.9.2." },
  meanings: MEANINGS,
};

const GUIDE = "Sprievodca vie vysvetliť, čo znamená pojem v aplikácii.";
const KIT_ADDS = "vlastné pojmy pre Sprievodcu";
const KIT_REASON = `Ponúknuté povýšenie na 0.43.0: ${GUIDE} Aplikácia doplní: ${KIT_ADDS} (0.43.0).`;
/** nex-app-kit 0.42.3 → 0.43.0 as the backend offers it — not marked. */
const KIT_OFFER: VersionProposalRead["upgrades"][number] = {
  package: "nex-app-kit",
  label: "šablóna aplikácie nex-app-kit",
  current: "0.42.3",
  target: "0.43.0",
  changes_behavior: true,
  accepted: false,
  reason: KIT_REASON,
  demands_app_work: true,
  changelog: [
    { version: "0.43.0", body: "", manager: GUIDE, changes_behavior: "yes", app_adds: KIT_ADDS, technical: "guide.explain()" },
  ],
  summary: { changes_behavior: true, undescribed: [], app_adds: [{ version: "0.43.0", text: KIT_ADDS }] },
};
/** NEX Legal Watch 01.01.2027, nothing marked — its tickets fix delivered code, so the fast fix 0.2.5 (DEV-1367). */
const LEGAL_WATCH_OFFERED: VersionProposalRead = {
  kind: { value: "fast_fix", reason: "Všetky tikety opravujú dodaný kód." },
  version_number: { value: "0.2.5", reason: "Rýchla oprava dostane ďalšie opravné číslo po poslednej hotovej verzii 0.2.4." },
  work_kind: { value: "fix", reason: "Všetky tikety opravujú chybu v dodanom kóde — neúčtuje sa." },
  upgrades: [KIT_OFFER],
  notes: [{ identifier: "DEV-348", text: "Zadanie verzie 0.1.0 — nie je to práca pre novú verziu." }],
  regular_number: { value: "0.3.0", reason: "Riadna verzia zvýši stredné číslo po najvyššej verzii projektu 0.2.4." },
  fast_fix_number: { value: "0.2.5", reason: "Rýchla oprava dostane ďalšie opravné číslo po poslednej hotovej verzii 0.2.4." },
  meanings: MEANINGS,
};
/** The same with nex-app-kit 0.43.0 marked — it asks the app for its own terms, so the regular version 0.3.0. */
const LEGAL_WATCH: VersionProposalRead = {
  ...LEGAL_WATCH_OFFERED,
  kind: { value: "version", reason: `Povýšenie nex-app-kit na 0.43.0 žiada od aplikácie doplniť: ${KIT_ADDS} (0.43.0).` },
  version_number: { value: "0.3.0", reason: "Riadna verzia zvýši stredné číslo po najvyššej verzii projektu 0.2.4." },
  upgrades: [{ ...KIT_OFFER, accepted: true }],
};
const KIT_CHECKBOX = "Zaradiť povýšenie šablóna aplikácie nex-app-kit na 0.43.0";

/** The proposal as the backend answers what was marked: the upgrade marked or not. */
function legalWatchAnswer(_id: string, ask: { accepted_upgrades?: string[] }) {
  return Promise.resolve(ask.accepted_upgrades?.includes("nex-app-kit") ? LEGAL_WATCH : LEGAL_WATCH_OFFERED);
}

function founded(over: Record<string, unknown> = {}) {
  return {
    id: "v-1",
    project_id: "p1",
    version_number: "0.1.0",
    name: null,
    status: "planned" as const,
    description: null,
    target_date: null,
    release_date: null,
    created_at: "2026-09-09T00:00:00Z",
    updated_at: "2026-09-09T00:00:00Z",
    fast_fix: false,
    tickets: [],
    ...over,
  };
}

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

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear(); // DEV-32: the Zadanie keeps a draft — one test must not leave it for the next
  listProjectsApiMock.mockResolvedValue({ items: [project], total: 1, skip: 0, limit: 100 });
  listVersionsMock.mockResolvedValue([]);
  getGitStatusApiMock.mockResolvedValue(cleanTree);
  // DEV-254: no conversion offer unless a test asks for one — the card stays out of every other test.
  getAppTemplateConversionApiMock.mockRejectedValue(new Error("bez ponuky"));
  commitGitApiMock.mockResolvedValue({ ok: true });
  discardGitApiMock.mockResolvedValue({ ok: true });
  // Nahliadnutie na disk je súčasťou zakladania — predvolene tam nič nie je (bežný prípad).
  peekZadanieOnDiskMock.mockResolvedValue({ content: "", relative_path: "" });
  proposeVersionApiMock.mockResolvedValue(FIRST);
  foundProposedVersionApiMock.mockResolvedValue(founded());
  postPipelineActionApiMock.mockResolvedValue({});
  // DEV-1109: no open ticket unless a test brings one.
  listPlaneTicketsMock.mockResolvedValue(planeAnswer([]));
  searchMock.mockReturnValue(new URLSearchParams());
});

async function renderPage() {
  const NewVersionPage = (await import("@/pages/NewVersionPage")).default;
  render(<NewVersionPage />);
}

const foundButton = () => screen.getByRole("button", { name: "Potvrdiť a založiť" });
const zadanieBox = () => screen.getByRole("textbox", { name: /^Zadanie/ });
const card = () => screen.findByRole("region", { name: "Návrh NEX Studio Visual" });
/** The proposal arrived and the button may be pressed. */
async function proposed() {
  await card();
  await waitFor(() => expect(foundButton()).toBeEnabled());
}
function lastFounding() {
  return foundProposedVersionApiMock.mock.calls.at(-1)?.[1];
}

describe("NewVersionPage — dirty-tree guard reports its failures", () => {
  it('says why "Uložiť ich" failed instead of silently re-showing the guard', async () => {
    getGitStatusApiMock.mockResolvedValue(dirtyTree);
    // What the container actually answers when the project's own pre-commit hook cannot run there.
    commitGitApiMock.mockRejectedValue(new ApiError(400, "Commit zlyhal: pre-commit hook (ruff) not found"));

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /uložiť ich/i }));

    expect(await screen.findByText(/Uloženie zmien zlyhalo/i)).toBeInTheDocument();
    expect(screen.getByText(/pre-commit hook \(ruff\) not found/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /uložiť ich/i })).toBeEnabled();
    expect(foundButton()).toBeDisabled();
  });

  it('says why "Zahodiť" failed', async () => {
    getGitStatusApiMock.mockResolvedValue(dirtyTree);
    discardGitApiMock.mockRejectedValue(new ApiError(400, "Zahodenie zmien zlyhalo"));

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /^zahodiť$/i }));
    await userEvent.click(screen.getByRole("button", { name: /naozaj zahodiť/i }));

    expect(await screen.findByText(/Zahodenie zmien zlyhalo — /i)).toBeInTheDocument();
    expect(foundButton()).toBeDisabled();
  });

  it("clears the guard when the commit really succeeds", async () => {
    getGitStatusApiMock.mockResolvedValueOnce(dirtyTree).mockResolvedValue(cleanTree);

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /uložiť ich/i }));

    await waitFor(() => expect(screen.queryByRole("button", { name: /uložiť ich/i })).not.toBeInTheDocument());
    expect(screen.queryByText(/zlyhalo/i)).not.toBeInTheDocument();
    await proposed();
  });

  it("does not pretend the tree is clean when the preflight itself fails", async () => {
    getGitStatusApiMock.mockRejectedValue(new ApiError(500, "git unavailable"));

    await renderPage();

    expect(await screen.findByText(/Overenie neuložených zmien projektu zlyhalo/i)).toBeInTheDocument();
    await card();
    expect(foundButton()).toBeDisabled();
  });
});

describe("NewVersionPage — a project built without a template is offered the conversion (DEV-254)", () => {
  const template = {
    id: "nsv-standard",
    label: "NSV štandard",
    description: "Ľavý panel, prihlásenie, Nastavenia a server ako v NSV — agent stavia len obrazovky aplikácie.",
  };
  const offer = { available: true, reason: null, templates: [template], default_template: "nsv-standard" };
  const conversion = () => screen.queryByText("Previesť projekt na šablónu aplikácie");

  it("converts on the click, says what happened and asks for the proposal and the tree again", async () => {
    getAppTemplateConversionApiMock.mockResolvedValue(offer);
    convertToAppTemplateApiMock.mockResolvedValue({ template: "nsv-standard", kit_version: "0.3.0" });

    await renderPage();
    expect(await screen.findByText("Previesť projekt na šablónu aplikácie")).toBeInTheDocument();
    await card();
    await userEvent.click(screen.getByRole("checkbox", { name: /Aplikácia používa AI agentov/ }));
    await userEvent.click(screen.getByRole("button", { name: "Previesť na NSV štandard" }));

    expect(convertToAppTemplateApiMock).toHaveBeenCalledWith("p1", "nsv-standard", true);
    expect(await screen.findByText(/Projekt je na šablóne aplikácie \(nex-app-kit v0\.3\.0\)/)).toBeInTheDocument();
    expect(conversion()).not.toBeInTheDocument();
    // The conversion moved nex-shared and added the kit — the upgrades the proposal offers are read again.
    await waitFor(() => expect(proposeVersionApiMock).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(getGitStatusApiMock).toHaveBeenCalledTimes(2));
  });

  it("says which packages the conversion raised for the template (DEV-504)", async () => {
    getAppTemplateConversionApiMock.mockResolvedValue(offer);
    convertToAppTemplateApiMock.mockResolvedValue({
      template: "nsv-standard",
      kit_version: "0.19.1",
      raised_packages: ["react-router-dom ^6.28.0 → ^7.1.0"],
    });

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

    expect(getAppTemplateConversionApiMock).not.toHaveBeenCalled();
    expect(conversion()).not.toBeInTheDocument();
  });

  it("„Teraz nie“ hides the offer and converts nothing", async () => {
    getAppTemplateConversionApiMock.mockResolvedValue(offer);

    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Teraz nie" }));

    expect(conversion()).not.toBeInTheDocument();
    expect(convertToAppTemplateApiMock).not.toHaveBeenCalled();
  });

  it.each([
    ["on a template", { template: "nsv-standard" }],
    ["a Web project", { type: "web" as const }],
  ])("a project %s is not asked about the conversion", async (_what, changes) => {
    getAppTemplateConversionApiMock.mockResolvedValue(offer);
    listProjectsApiMock.mockResolvedValue({ items: [{ ...project, ...changes }], total: 1, skip: 0, limit: 100 });

    await renderPage();
    expect(await screen.findByText("Demo")).toBeInTheDocument();
    await card();

    expect(getAppTemplateConversionApiMock).not.toHaveBeenCalled();
    expect(conversion()).not.toBeInTheDocument();
  });
});

describe("NewVersionPage — the cockpit proposes the new version (DEV-1329)", () => {
  const released = { id: "v-092", version_number: "0.9.2", status: "released", created_at: "2026-12-30T00:00:00Z" };
  const uatBug = planeTicket(1326, {
    title: "Export nefunguje",
    ticket_type: "Bug",
    work_kind: "fix",
    work_kind_label: "Oprava (BUG)",
    uat_origin: "broken",
  });

  it("with nothing marked it proposes the first version and says why for each field", async () => {
    await renderPage();

    const proposal = await card();
    expect(within(proposal).getByText("Riadna verzia")).toBeInTheDocument();
    expect(within(proposal).getByText(/Nie je označený tiket s prácou/)).toBeInTheDocument();
    expect(within(proposal).getAllByText("Prvá verzia projektu.")).not.toHaveLength(0);
    expect(within(proposal).getByText("Zmena alebo nová práca")).toBeInTheDocument();
    expect(within(proposal).getByText(MEANINGS.version)).toBeInTheDocument();
    const upgrades = screen.getByRole("region", { name: "Povýšenia knižníc" });
    expect(within(upgrades).getByText("Knižnice projektu sú aktuálne — nie je čo povýšiť.")).toBeInTheDocument();
    expect(proposeVersionApiMock).toHaveBeenCalledWith("p1", {
      ticket_ids: [],
      intent: "",
      major: false,
      accepted_upgrades: [],
    });
  });

  it("the ticket list says what decides: the type, the work kind, the test in UAT and a version's brief", async () => {
    listPlaneTicketsMock.mockResolvedValue(
      planeAnswer([uatBug, planeTicket(348, { ticket_type: "Task", work_kind_label: "Požiadavka (CHR)", brief_of: "0.1.0" })]),
    );

    await renderPage();

    const offered = await screen.findByRole("region", { name: "Nezaradené tikety projektu" });
    expect(await within(offered).findByText("Nefunguje v UAT")).toBeInTheDocument();
    expect(within(offered).getByText("Bug")).toBeInTheDocument();
    expect(within(offered).getByText("Oprava (BUG)")).toBeInTheDocument();
    expect(within(offered).getByText("Zadanie verzie 0.1.0 — nie je to práca pre novú verziu.")).toBeInTheDocument();
    // Nothing is marked for the person — not even the ticket that is work.
    expect(within(offered).getByRole("checkbox", { name: /DEV-1326/ })).not.toBeChecked();
    expect(within(offered).getByRole("checkbox", { name: /DEV-348/ })).not.toBeChecked();
  });

  it("NEX DualBook: the ticket from UAT is proposed as the fast fix 0.9.3, founded with one click and its page opens", async () => {
    listVersionsMock.mockResolvedValue([released]);
    listPlaneTicketsMock.mockResolvedValue(planeAnswer([uatBug]));
    proposeVersionApiMock.mockImplementation((_id: string, ask: { ticket_ids: string[] }) =>
      Promise.resolve(ask.ticket_ids.length ? DUALBOOK : FIRST),
    );
    foundProposedVersionApiMock.mockResolvedValue(founded({ id: "v-fix", version_number: "0.9.3", fast_fix: true }));

    await renderPage();
    await userEvent.click(await screen.findByRole("checkbox", { name: /DEV-1326/ }));

    const proposal = await card();
    expect(await within(proposal).findByText("Rýchla oprava")).toBeInTheDocument();
    expect(within(proposal).getByText("0.9.3")).toBeInTheDocument();
    expect(within(proposal).getByText(DUALBOOK.kind.reason)).toBeInTheDocument();
    expect(within(proposal).getByText("Oprava chyby v dodanom kóde")).toBeInTheDocument();
    expect(proposeVersionApiMock).toHaveBeenLastCalledWith("p1", expect.objectContaining({ ticket_ids: ["x1326"] }));

    await userEvent.click(foundButton());

    await waitFor(() => expect(navigateMock).toHaveBeenCalledWith("/projects/demo/versions/v-fix"));
    expect(lastFounding()).toEqual(
      expect.objectContaining({
        ticket_ids: ["x1326"],
        chosen: { kind: "fast_fix", version_number: "0.9.3", work_kind: "fix" },
        reasons: {},
        accepted_upgrades: [],
      }),
    );
    // A fast fix waits on its page for more tickets — nothing starts here.
    expect(postPipelineActionApiMock).not.toHaveBeenCalled();
  });

  it("NEX Legal Watch: nothing is marked for him; the upgrade says what the app adds, marked it makes the regular version 0.3.0 and is founded with it", async () => {
    proposeVersionApiMock.mockImplementation(legalWatchAnswer);
    foundProposedVersionApiMock.mockResolvedValue(founded({ id: "v-030", version_number: "0.3.0" }));

    await renderPage();

    // The offer — unmarked, with what it brings and that the app has to add something to take it.
    const upgrades = await screen.findByRole("region", { name: "Povýšenia knižníc" });
    expect(within(upgrades).getByRole("checkbox", { name: KIT_CHECKBOX })).not.toBeChecked();
    expect(within(upgrades).getByText(KIT_REASON)).toBeInTheDocument();
    expect(within(upgrades).getByText("Aplikácia doplní — riadna verzia")).toBeInTheDocument();
    const proposal = await card();
    expect(await within(proposal).findByText("0.2.5")).toBeInTheDocument();
    expect(within(proposal).getByText("Rýchla oprava")).toBeInTheDocument();
    expect(within(proposal).getByText(MEANINGS.fast_fix)).toBeInTheDocument();

    await userEvent.click(within(upgrades).getByRole("checkbox", { name: KIT_CHECKBOX }));

    // Marked, the kind is decided again — and the card names the upgrade that decided it.
    await waitFor(() =>
      expect(proposeVersionApiMock).toHaveBeenLastCalledWith("p1", expect.objectContaining({ accepted_upgrades: ["nex-app-kit"] })),
    );
    expect(await within(proposal).findByText("0.3.0")).toBeInTheDocument();
    expect(within(proposal).getByText(LEGAL_WATCH.kind.reason)).toBeInTheDocument();
    expect(within(proposal).getByText(MEANINGS.version)).toBeInTheDocument();
    expect(within(proposal).getByText("DEV-348")).toBeInTheDocument();
    expect(within(proposal).getByText(/Zadanie verzie 0\.1\.0 — nie je to práca/)).toBeInTheDocument();
    expect(screen.queryByText(/Napíš dôvod zmeny/)).not.toBeInTheDocument();

    await userEvent.click(foundButton());

    await waitFor(() => expect(navigateMock).toHaveBeenCalledWith("/ai-agent"));
    expect(lastFounding()).toEqual(
      expect.objectContaining({
        chosen: { kind: "version", version_number: "0.3.0", work_kind: "fix" },
        reasons: {},
        accepted_upgrades: ["nex-app-kit"],
      }),
    );
    expect(postPipelineActionApiMock).toHaveBeenCalledWith("v-030", { action: "start" });
  });

  it("„Zmeniť“: a changed field asks for its reason — without it nothing is founded; the reason goes with the founding", async () => {
    listVersionsMock.mockResolvedValue([released]);
    proposeVersionApiMock.mockResolvedValue(DUALBOOK);
    foundProposedVersionApiMock.mockResolvedValue(founded({ id: "v-0100", version_number: "0.10.0" }));

    await renderPage();
    await proposed();
    await userEvent.click(screen.getByRole("button", { name: "Zmeniť" }));
    await userEvent.click(screen.getByRole("radio", { name: "Riadna verzia" }));

    // The number follows the kind — a regular version after the highest, with its own reason.
    expect(within(await card()).getByRole("textbox", { name: "Číslo verzie" })).toHaveValue("0.10.0");
    expect(screen.getByText(DUALBOOK.regular_number.reason)).toBeInTheDocument();
    expect(screen.getByText("Napíš dôvod zmeny: druh.")).toBeInTheDocument();
    expect(foundButton()).toBeDisabled();

    await userEvent.type(screen.getByRole("textbox", { name: "Dôvod zmeny: Druh" }), "Zákazník chce aj nový prehľad.");
    await userEvent.click(foundButton());

    await waitFor(() => expect(foundProposedVersionApiMock).toHaveBeenCalledTimes(1));
    expect(lastFounding()).toEqual(
      expect.objectContaining({
        chosen: { kind: "version", version_number: "0.10.0", work_kind: "fix" },
        reasons: { kind: "Zákazník chce aj nový prehľad." },
      }),
    );
  });

  it("the number of a fast fix is not typed — it is its finished version's", async () => {
    listVersionsMock.mockResolvedValue([released]);
    proposeVersionApiMock.mockResolvedValue(DUALBOOK);

    await renderPage();
    await proposed();
    await userEvent.click(screen.getByRole("button", { name: "Zmeniť" }));

    expect(screen.queryByRole("textbox", { name: "Číslo verzie" })).not.toBeInTheDocument();
    expect(screen.getByText(/Číslo rýchlej opravy určuje posledná hotová verzia/)).toBeInTheDocument();
  });

  it("a project without a finished version cannot be changed to a fast fix — the choice says why", async () => {
    await renderPage();
    await proposed();
    await userEvent.click(screen.getByRole("button", { name: "Zmeniť" }));

    expect(screen.getByRole("radio", { name: "Rýchla oprava" })).toBeDisabled();
    expect(screen.getByText("Rýchla oprava opravuje hotovú verziu — projekt ešte žiadnu nemá.")).toBeInTheDocument();
  });

  it("an upgrade unmarked again is asked without it and needs no reason — it is his marking, not a change of the proposal", async () => {
    proposeVersionApiMock.mockImplementation(legalWatchAnswer);

    await renderPage();
    const upgrades = await screen.findByRole("region", { name: "Povýšenia knižníc" });
    await userEvent.click(within(upgrades).getByRole("checkbox", { name: KIT_CHECKBOX }));
    expect(await within(await card()).findByText("0.3.0")).toBeInTheDocument();
    await userEvent.click(within(upgrades).getByRole("checkbox", { name: KIT_CHECKBOX }));

    await waitFor(() =>
      expect(proposeVersionApiMock).toHaveBeenLastCalledWith("p1", expect.objectContaining({ accepted_upgrades: [] })),
    );
    expect(await within(await card()).findByText("0.2.5")).toBeInTheDocument();
    expect(screen.queryByText(/Napíš dôvod zmeny/)).not.toBeInTheDocument();
    expect(foundButton()).toBeEnabled();
  });

  it("an upgrade no longer offered is no longer marked — the founding would refuse it", async () => {
    const upToDate = { ...LEGAL_WATCH_OFFERED, upgrades: [] };
    let calls = 0;
    proposeVersionApiMock.mockImplementation(() => Promise.resolve(++calls === 1 ? LEGAL_WATCH_OFFERED : upToDate));
    foundProposedVersionApiMock.mockResolvedValue(founded({ id: "v-fix", version_number: "0.2.5", fast_fix: true }));

    await renderPage();
    const upgrades = await screen.findByRole("region", { name: "Povýšenia knižníc" });
    await userEvent.click(within(upgrades).getByRole("checkbox", { name: KIT_CHECKBOX }));
    expect(await within(upgrades).findByText("Knižnice projektu sú aktuálne — nie je čo povýšiť.")).toBeInTheDocument();

    await waitFor(() =>
      expect(proposeVersionApiMock).toHaveBeenLastCalledWith("p1", expect.objectContaining({ accepted_upgrades: [] })),
    );
    await userEvent.click(foundButton());
    await waitFor(() => expect(foundProposedVersionApiMock).toHaveBeenCalledTimes(1));
    expect(lastFounding()).toEqual(expect.objectContaining({ accepted_upgrades: [] }));
  });

  it("the card says what the kind chosen means", async () => {
    listVersionsMock.mockResolvedValue([released]);
    proposeVersionApiMock.mockResolvedValue(DUALBOOK);

    await renderPage();
    const proposal = await card();
    expect(await within(proposal).findByText(MEANINGS.fast_fix)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Zmeniť" }));
    await userEvent.click(screen.getByRole("radio", { name: "Riadna verzia" }));

    expect(within(proposal).getByText(MEANINGS.version)).toBeInTheDocument();
    expect(within(proposal).queryByText(MEANINGS.fast_fix)).not.toBeInTheDocument();
  });

  it("a ticket marked asks for the proposal at once — no pause after the click", async () => {
    listPlaneTicketsMock.mockResolvedValue(planeAnswer([uatBug]));
    await renderPage();
    await proposed();

    await userEvent.click(screen.getByRole("checkbox", { name: /DEV-1326/ }));

    expect(proposeVersionApiMock).toHaveBeenLastCalledWith("p1", expect.objectContaining({ ticket_ids: ["x1326"] }));
  });

  it("the Zadanie asks once it has words, not again for every word typed on; the name never asks", async () => {
    await renderPage();
    await proposed();
    await userEvent.type(zadanieBox(), "Nový");
    await waitFor(() =>
      expect(proposeVersionApiMock).toHaveBeenLastCalledWith("p1", expect.objectContaining({ intent: "Nový" })),
    );
    const asked = proposeVersionApiMock.mock.calls.length;

    await userEvent.type(zadanieBox(), " modul platieb.");
    await userEvent.type(screen.getByRole("textbox", { name: /^Názov/ }), "Platby");
    await new Promise((resolve) => setTimeout(resolve, SETTINGS.PROPOSAL_INTENT_PAUSE_MS + 200));

    expect(proposeVersionApiMock).toHaveBeenCalledTimes(asked);
  });

  it("an answer a newer ask overtook is not shown", async () => {
    listPlaneTicketsMock.mockResolvedValue(planeAnswer([uatBug]));
    await renderPage();
    await proposed();
    let answerLate: (p: VersionProposalRead) => void = () => {};
    proposeVersionApiMock
      .mockImplementationOnce(() => new Promise<VersionProposalRead>((resolve) => (answerLate = resolve)))
      .mockResolvedValueOnce(FIRST);
    const ticket = screen.getByRole("checkbox", { name: /DEV-1326/ });

    await userEvent.click(ticket); // marked — its answer comes late
    await userEvent.click(ticket); // unmarked again — answered at once
    answerLate(DUALBOOK);
    await new Promise((resolve) => setTimeout(resolve, 50));

    expect(within(await card()).getByText("Riadna verzia")).toBeInTheDocument();
    expect(within(await card()).queryByText("Rýchla oprava")).not.toBeInTheDocument();
  });

  it("a word typed and deleted within the pause asks nothing — the proposal could not change", async () => {
    await renderPage();
    await proposed();
    const asked = proposeVersionApiMock.mock.calls.length;

    await userEvent.type(zadanieBox(), "a{Backspace}");
    await new Promise((resolve) => setTimeout(resolve, SETTINGS.PROPOSAL_INTENT_PAUSE_MS + 200));

    expect(proposeVersionApiMock).toHaveBeenCalledTimes(asked);
  });

  it("„Výrazná zmena“ asks for a new major number; the Zadanie goes with the proposal and the founding", async () => {
    await renderPage();
    await proposed();

    await userEvent.click(screen.getByRole("checkbox", { name: /Výrazná zmena aplikácie/ }));
    await userEvent.type(zadanieBox(), "Nový modul platieb.");

    // The proposal hears that there are words (the rule reads only that); the founding gets them all.
    await waitFor(() =>
      expect(proposeVersionApiMock).toHaveBeenLastCalledWith(
        "p1",
        expect.objectContaining({ major: true, intent: expect.stringMatching(/^Nový/) }),
      ),
    );
    await userEvent.click(foundButton());
    await waitFor(() =>
      expect(lastFounding()).toEqual(expect.objectContaining({ major: true, intent: "Nový modul platieb." })),
    );
  });

  it("a founding refused says why and reads the tree again — an upgrade may have left files unsaved", async () => {
    proposeVersionApiMock.mockResolvedValue(LEGAL_WATCH);
    foundProposedVersionApiMock.mockRejectedValue(
      new ApiError(400, "Bad Request", {
        detail: "Verzia sa nezaložila — povýšenie šablóna aplikácie nex-app-kit na 0.43.0 sa nepodarilo: npm zlyhal",
      }),
    );

    await renderPage();
    await proposed();
    await userEvent.click(foundButton());

    expect(await screen.findByText(/Verzia sa nezaložila — povýšenie šablóna aplikácie nex-app-kit/)).toBeInTheDocument();
    await waitFor(() => expect(getGitStatusApiMock).toHaveBeenCalledTimes(2));
    expect(navigateMock).not.toHaveBeenCalled();
  });

  it("a start that failed keeps the founded version on the page with the start to try again", async () => {
    foundProposedVersionApiMock.mockResolvedValue(founded({ id: "v-1" }));
    postPipelineActionApiMock.mockRejectedValueOnce(new ApiError(400, "Bad Request", { detail: "Agent ešte pracuje." }));

    await renderPage();
    await proposed();
    await userEvent.click(foundButton());

    expect(await screen.findByText(/Spustenie tvorby špecifikácie zlyhalo/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Spustiť tvorbu špecifikácie" }));
    await waitFor(() => expect(navigateMock).toHaveBeenCalledWith("/ai-agent"));
    expect(foundProposedVersionApiMock).toHaveBeenCalledTimes(1);
  });
});

describe("NewVersionPage — existujúce zadanie sa neprepíše ticho (ICCINT-71, DEV-40)", () => {
  const NA_DISKU = "# Zadanie na disku\n\nPôvodný text.";
  const zrazka = () =>
    new ApiError(409, "conflict", { detail: { message: "Pre túto verziu už zadanie existuje.", existing: NA_DISKU } });

  async function zalozAZrazka() {
    foundProposedVersionApiMock.mockRejectedValueOnce(zrazka()).mockResolvedValue(founded());
    await renderPage();
    await proposed();
    await userEvent.type(zadanieBox(), "Jedna veta.");
    await userEvent.click(foundButton());
    await screen.findByRole("button", { name: "Nahradiť mojím textom" });
  }

  it("ukáže text z disku a tri voľby; nič sa nezaložilo a bez kliknutia sa nič nezapíše", async () => {
    await zalozAZrazka();

    expect(screen.getByText(/Pôvodný text\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Doplniť môj text na koniec" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Prevziať text z disku do poľa" })).toBeInTheDocument();
    expect(foundProposedVersionApiMock).toHaveBeenCalledTimes(1);
    expect(navigateMock).not.toHaveBeenCalled();
  });

  it("„Nahradiť“ založí verziu s jeho textom jeho rozhodnutím", async () => {
    await zalozAZrazka();
    await userEvent.click(screen.getByRole("button", { name: "Nahradiť mojím textom" }));

    await waitFor(() => expect(foundProposedVersionApiMock).toHaveBeenCalledTimes(2));
    expect(lastFounding()).toEqual(expect.objectContaining({ intent: "Jedna veta.", replace_existing: true }));
    await waitFor(() => expect(navigateMock).toHaveBeenCalledWith("/ai-agent"));
  });

  it("„Doplniť“ založí verziu s jeho textom za textom z disku, overeným proti disku", async () => {
    await zalozAZrazka();
    await userEvent.click(screen.getByRole("button", { name: "Doplniť môj text na koniec" }));

    await waitFor(() => expect(foundProposedVersionApiMock).toHaveBeenCalledTimes(2));
    expect(lastFounding()).toEqual(
      expect.objectContaining({ intent: `${NA_DISKU}\n\nJedna veta.`, based_on: NA_DISKU, replace_existing: false }),
    );
  });

  it("prevzatý text z disku sa po úprave založí — ako úprava toho, čo videl", async () => {
    await zalozAZrazka();
    await userEvent.click(screen.getByRole("button", { name: "Prevziať text z disku do poľa" }));
    expect(zadanieBox()).toHaveValue(NA_DISKU);

    await userEvent.type(zadanieBox(), " Doplnené.");
    await userEvent.click(foundButton());

    await waitFor(() => expect(foundProposedVersionApiMock).toHaveBeenCalledTimes(2));
    expect(lastFounding()).toEqual(expect.objectContaining({ intent: `${NA_DISKU} Doplnené.`, based_on: NA_DISKU }));
  });
});

describe("NewVersionPage — pripravené zadanie sa ukáže UŽ pri zakladaní (ICCINT-90)", () => {
  it("ukáže pripravené zadanie pre navrhnuté číslo, do poľa nesiahne a nič nezaloží", async () => {
    peekZadanieOnDiskMock.mockResolvedValue({
      content: "Sedem strán rozmyslenej práce.",
      relative_path: "docs/specs/versions/v0.1.0/customer-requirements.md",
    });

    await renderPage();

    expect(await screen.findByText(/už na disku pripravené zadanie leží/i, undefined, { timeout: 2000 })).toBeInTheDocument();
    expect(peekZadanieOnDiskMock).toHaveBeenCalledWith("p1", "0.1.0");
    expect(screen.getByText("Sedem strán rozmyslenej práce.")).toBeInTheDocument();
    expect(zadanieBox()).toHaveValue("");
    expect(foundProposedVersionApiMock).not.toHaveBeenCalled();
  });

  it("nezakričí o zadaní, keď na disku pre toto číslo verzie nič nie je", async () => {
    await renderPage();
    await waitFor(() => expect(peekZadanieOnDiskMock).toHaveBeenCalled(), { timeout: 2000 });

    expect(screen.queryByText(/pripravené zadanie leží/i)).not.toBeInTheDocument();
  });
});

describe("NewVersionPage — rozpísané zadanie prežije odchod na inú obrazovku (DEV-32)", () => {
  it("po návrate je text späť s poznámkou, že je jeho; po založení sa zabudne", async () => {
    const NewVersionPage = (await import("@/pages/NewVersionPage")).default;

    const first = render(<NewVersionPage />);
    await card();
    await userEvent.type(zadanieBox(), "Platby cez banku.");
    first.unmount();

    render(<NewVersionPage />);
    await waitFor(() => expect(zadanieBox()).toHaveValue("Platby cez banku."));
    expect(screen.getByText("Obnovený rozpísaný text — pokračuj, alebo ho prepíš.")).toBeInTheDocument();

    await proposed();
    await userEvent.click(foundButton());
    await waitFor(() => expect(lastFounding()).toEqual(expect.objectContaining({ intent: "Platby cez banku." })));
    await waitFor(() => expect(window.localStorage.getItem(`nex.draft.zadanie-novej-verzie.${project.id}`)).toBeNull());
  });
});

describe("NewVersionPage — the engine refuses founding over unsaved work (DEV-175)", () => {
  it("⚠️ a tree that got dirty after the page looked shows the guard with Uložiť / Zahodiť and blocks founding", async () => {
    foundProposedVersionApiMock.mockRejectedValue(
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
    await proposed();
    await userEvent.click(foundButton());

    expect(await screen.findByText("Projekt má 1 zmenu, ktorá nebola uložená")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Uložiť ju" })).toBeInTheDocument();
    expect(foundButton()).toBeDisabled();
    expect(postPipelineActionApiMock).not.toHaveBeenCalled();
  });
});

describe("NewVersionPage — the open tickets no version solves yet are marked where it is founded (DEV-1109)", () => {
  const released = { id: "v-150", version_number: "1.5.0", status: "released", created_at: "2026-12-30T00:00:00Z" };
  const free = planeTicket(12, { title: "Faktúra sa nespracuje", state: "Todo", doer: "Andros Dedo" });
  const PLANE_DID_NOT_MOVE = "Zmena je uložená, ale tiket DEV-12 v Plane sa neposunul: Plane neodpovedá.";
  const list = () => screen.findByRole("region", { name: "Nezaradené tikety projektu" });

  beforeEach(() => {
    listPlaneTicketsMock.mockResolvedValue(
      planeAnswer([free, planeTicket(11, { in_version: "v1.4.0" }), planeTicket(10, { fix_version: "v1.3.1" })]),
    );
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

  it("founds the version with the marked tickets and says what became of them before it starts — Plane's refusal too", async () => {
    foundProposedVersionApiMock.mockResolvedValue(
      founded({
        tickets: [{ issue_id: "x12", identifier: "DEV-12", version_number: "0.1.0", plane_warning: PLANE_DID_NOT_MOVE }],
      }),
    );
    await renderPage();

    await userEvent.click(await screen.findByRole("checkbox", { name: /DEV-12/ }));
    await waitFor(() =>
      expect(proposeVersionApiMock).toHaveBeenLastCalledWith("p1", expect.objectContaining({ ticket_ids: ["x12"] })),
    );
    await proposed();
    await userEvent.click(foundButton());

    expect(
      await screen.findByText(
        "Zaradené tikety: DEV-12 — Príprava ich dostane v úvodnom zadaní a po nasadení do PROD ich NEX Studio Visual uzavrie.",
      ),
    ).toBeInTheDocument();
    expect(lastFounding()).toEqual(expect.objectContaining({ ticket_ids: ["x12"] }));
    expect(screen.getByText(PLANE_DID_NOT_MOVE)).toBeInTheDocument();
    expect(postPipelineActionApiMock).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Spustiť tvorbu špecifikácie" }));
    await waitFor(() => expect(navigateMock).toHaveBeenCalledWith("/ai-agent"));
  });

  it("a ticket not marked stays out of the version", async () => {
    await renderPage();

    await screen.findByRole("checkbox", { name: /DEV-12/ });
    await proposed();
    await userEvent.click(foundButton());

    await waitFor(() => expect(lastFounding()).toEqual(expect.objectContaining({ ticket_ids: [] })));
  });

  it("when Plane does not answer, the list says so and the version is still proposed and founded", async () => {
    listPlaneTicketsMock.mockRejectedValue(new ApiError(502, "Bad Gateway", { detail: "Plane neodpovedá." }));
    await renderPage();

    expect(await screen.findByText("Tikety z Plane sa nepodarilo načítať — Plane neodpovedá.")).toBeInTheDocument();
    await proposed();
  });

  it("a fast fix whose ticket Plane did not move says so before its page opens", async () => {
    listVersionsMock.mockResolvedValue([released]);
    proposeVersionApiMock.mockResolvedValue({
      ...DUALBOOK,
      version_number: { value: "1.5.1", reason: "x" },
      fast_fix_number: { value: "1.5.1", reason: "x" },
    });
    foundProposedVersionApiMock.mockResolvedValue(
      founded({
        id: "v-fix",
        version_number: "1.5.1",
        fast_fix: true,
        tickets: [{ issue_id: "x12", identifier: "DEV-12", version_number: "1.5.1", plane_warning: PLANE_DID_NOT_MOVE }],
      }),
    );
    await renderPage();

    await userEvent.click(await within(await list()).findByRole("checkbox", { name: /DEV-12/ }));
    await proposed();
    await userEvent.click(foundButton());

    expect(await screen.findByText(PLANE_DID_NOT_MOVE)).toBeInTheDocument();
    expect(navigateMock).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Otvoriť rýchlu opravu" }));
    expect(navigateMock).toHaveBeenCalledWith("/projects/demo/versions/v-fix");
  });
});

describe("NewVersionPage — opened from the UAT page with the tickets of the cards a new version fixes (DEV-1331)", () => {
  beforeEach(() => {
    searchMock.mockReturnValue(new URLSearchParams("tickets=DEV-12,DEV-14,DEV-99"));
    listPlaneTicketsMock.mockResolvedValue(planeAnswer([planeTicket(12), planeTicket(13), planeTicket(14)]));
  });

  it("marks the tickets the UAT page named and proposes the version with them", async () => {
    await renderPage();

    expect(await screen.findByRole("checkbox", { name: /DEV-12/ })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: /DEV-13/ })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: /DEV-14/ })).toBeChecked();
    await waitFor(() =>
      expect(proposeVersionApiMock).toHaveBeenLastCalledWith("p1", expect.objectContaining({ ticket_ids: ["x12", "x14"] })),
    );
  });

  it("a ticket the person unmarks stays unmarked — the page marks them once", async () => {
    await renderPage();

    const twelve = await screen.findByRole("checkbox", { name: /DEV-12/ });
    await waitFor(() => expect(twelve).toBeChecked());
    await userEvent.click(twelve);

    await waitFor(() =>
      expect(proposeVersionApiMock).toHaveBeenLastCalledWith("p1", expect.objectContaining({ ticket_ids: ["x14"] })),
    );
    expect(screen.getByRole("checkbox", { name: /DEV-12/ })).not.toBeChecked();
  });
});
