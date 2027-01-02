/**
 * DEV-980 — Tester UAT on the UAT page: the Manažér starts it for the version in a customer's UAT, follows the card it
 * tries and stops it. DEV-982 — what it found stands on the cards: the card it tries now, a card it left for a person
 * with why, and what it recorded (read again as it records).
 *
 * 28.12.2026 the Director: „Skúšky UAT robíš ty … chcel by som aby sme to zabudovali do kokpitu … A každý projekt bude
 * testovať sám seba“ — and on the plan of six steps: „schvaľujem“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { skusac, api } = vi.hoisted(() => ({
  skusac: {
    getSkusacRun: vi.fn(),
    startSkusac: vi.fn(),
    stopSkusac: vi.fn(),
    skusacScreenshotPath: (id: string) => `/skusac/results/${id}/screenshot`,
  },
  api: { fetchBlob: vi.fn() },
}));
vi.mock("@/services/api/skusac", () => skusac);
vi.mock("@/services/api", () => api);
vi.mock("@/services/api/deploy", () => ({ getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() }));

import UatCards from "@/components/deploy/UatCards";
import { runSummary, SKUSAC_POLL_MS } from "@/lib/skusac";
import { getUatChecks, getUatGuide } from "@/services/api/deploy";
import type { DeployMatrixRow, SkusacRun, UatGuide, UatProgress } from "@/types/deploy";
import { asTheServerAnswers, type RunWithoutLeft } from "@/__tests__/skusacRunAnswer";

const MAGER = {
  customer_id: "mager",
  customer_name: "MÁGERSTAV s.r.o.",
  uat_version: "2.5.1",
  uat_versions_to_test: ["2.5.1"],
} as unknown as DeployMatrixRow;
const NONE = {
  customer_id: "icc",
  customer_name: "ICC s.r.o.",
  uat_version: null,
} as unknown as DeployMatrixRow;

const GUIDE = {
  version_number: "2.5.1",
  source: "guide",
  sections: [
    { title: "Prílohy e-mailu", steps: ["Otvor faktúru s prílohou."], expected: ["Pri CSV je veta."] },
    { title: "Spotreba AI", steps: ["Otvor Nastavenia."], expected: ["Spotreba sa ukáže."] },
  ],
  nothing_to_test: null,
  changes: [],
  logins: [],
} as unknown as UatGuide;

const PROGRESS = {
  version_number: "2.5.1",
  items: ["Prílohy e-mailu", "Spotreba AI"],
  checks: [],
  tested: 0,
  total: 2,
  untested: ["Prílohy e-mailu", "Spotreba AI"],
  broken: [],
} as unknown as UatProgress;

function run(over: Partial<RunWithoutLeft> = {}): SkusacRun {
  return asTheServerAnswers({
    id: "run-1",
    customer_id: "mager",
    version_number: "2.5.1",
    status: "running",
    cards: ["Prílohy e-mailu", "Spotreba AI"],
    current: "Prílohy e-mailu",
    started_by: "Manažér",
    error: null,
    created_at: "2026-12-28T21:00:00Z",
    started_at: "2026-12-28T21:00:01Z",
    finished_at: null,
    // DEV-1037 — a step carries the backend's sentence about it, not the browser command.
    steps: [{ card: "Prílohy e-mailu", tool: "sign_in", target: "prihlasuje sa ako správca", at: "2026-12-28T21:00:02Z" }],
    results: [],
    come_backs: [],
    ...over,
  });
}

const RESULT = {
  id: "res-1",
  item: "Prílohy e-mailu",
  outcome: "broken" as const,
  said: "Pri CSV chýba veta.",
  quote: "FAKT.csv CSV",
  url: "https://uat-mager-inbox.icc.sk/invoices/1",
  has_screenshot: true,
  steps: 12,
  seconds: 80,
  ticket: "DEV-12",
  ticket_error: null,
  for_cockpit: false,
  created_at: "2026-12-28T21:02:00Z",
};

/** The record Tester's broken result made (DEV-981). */
const RECORDED = {
  ...PROGRESS,
  checks: [
    {
      item: "Prílohy e-mailu",
      status: "broken",
      note: "Pri CSV chýba veta.",
      checked_by: "Tester UAT",
      updated_at: "2026-12-28T21:02:00Z",
      skusac_result_id: "res-1",
      quote: "FAKT.csv CSV",
      has_screenshot: true,
      ticket: "DEV-12",
    },
  ],
  broken: ["Prílohy e-mailu"],
  untested: ["Spotreba AI"],
} as unknown as UatProgress;

const cards = (rows: DeployMatrixRow[], tester = false) => (
  <UatCards
    appName="NEX Inbox"
    byTicket={false}
    slug="nex-inbox"
    rows={rows}
    tester={tester}
    onAccept={vi.fn()}
    onProd={vi.fn()}
  />
);

const badge = (title: string) => screen.getByRole("button", { name: new RegExp(title) });

beforeEach(() => {
  vi.useRealTimers();
  Object.values(skusac).forEach((f) => typeof f === "function" && "mockReset" in f && f.mockReset());
  api.fetchBlob.mockReset();
  vi.mocked(getUatGuide).mockReset().mockResolvedValue(GUIDE);
  vi.mocked(getUatChecks).mockReset().mockResolvedValue(PROGRESS);
  window.sessionStorage.clear();
});

describe("Tester UAT on the UAT page", () => {
  it("offers a start for the customer whose UAT runs a version and starts it", async () => {
    skusac.getSkusacRun.mockResolvedValue(null);
    // DEV-1112 — a run asked for where another goes waits in the queue and says so, it is not refused.
    skusac.startSkusac.mockResolvedValue(
      run({
        status: "queued",
        current: null,
        steps: [],
        queue_place: 2,
        waits_for: "čaká na MÁGERSTAV — beží NEX DualBook 0.8.2",
      }),
    );
    render(cards([MAGER, NONE]));

    fireEvent.click(await screen.findByRole("button", { name: "Spustiť Testera" }));

    expect(skusac.getSkusacRun).toHaveBeenCalledWith("mager", "2.5.1");
    expect(skusac.getSkusacRun).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(skusac.startSkusac).toHaveBeenCalledWith("mager", "2.5.1"));
    expect(await screen.findByText(/V rade — 2\. — čaká na MÁGERSTAV — beží NEX DualBook 0\.8\.2\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Zastaviť Testera" })).toBeEnabled();
    expect(screen.queryByText(/ICC s\.r\.o\./)).not.toBeInTheDocument();
  });

  it("follows a running run on the card it tries until it ends, reads what it recorded, and lets the Manažér stop it", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    skusac.getSkusacRun
      .mockResolvedValueOnce(run())
      .mockResolvedValueOnce(
        run({ status: "done", current: null, finished_at: "2026-12-28T21:05:00Z", results: [RESULT] }),
      );
    skusac.stopSkusac.mockResolvedValue(run());
    render(cards([MAGER]));

    // DEV-1039 — the bar names the card's number on the page.
    expect(await screen.findByText("Skúša kartu 1. „Prílohy e-mailu“ — 1. z 2 v tomto behu.")).toBeInTheDocument();
    expect(screen.getByText("prihlasuje sa ako správca")).toBeInTheDocument();
    expect(screen.queryByText(/sign_in/)).not.toBeInTheDocument();
    await waitFor(() => expect(badge("Prílohy e-mailu")).toHaveTextContent("Skúša Tester"));
    expect(badge("Spotreba AI")).toHaveTextContent("Čaká");
    fireEvent.click(screen.getByRole("button", { name: "Zastaviť Testera" }));
    await waitFor(() => expect(skusac.stopSkusac).toHaveBeenCalledWith("run-1"));

    vi.mocked(getUatChecks).mockResolvedValue(RECORDED);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(SKUSAC_POLL_MS);
    });
    expect(await screen.findByText(/^Hotovo .*: nefunguje 1\.$/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Spustiť Testera znova" })).toBeInTheDocument();
    await waitFor(() => expect(badge("Prílohy e-mailu")).toHaveTextContent("Nefunguje"));
  });

  it("shows on the card what Tester recorded, with the quote, the screenshot on request and the ticket", async () => {
    skusac.getSkusacRun.mockResolvedValue(run({ status: "done", current: null, results: [RESULT] }));
    vi.mocked(getUatChecks).mockResolvedValue(RECORDED);
    api.fetchBlob.mockResolvedValue(new Blob(["png"], { type: "image/png" }));
    URL.createObjectURL = vi.fn(() => "blob:skusac");
    URL.revokeObjectURL = vi.fn();
    render(cards([MAGER]));

    await waitFor(() => expect(badge("Prílohy e-mailu")).toHaveTextContent("Nefunguje"));
    fireEvent.click(badge("Prílohy e-mailu"));
    const card = within(badge("Prílohy e-mailu").closest("li") as HTMLElement);
    expect(card.getByText(/Nefunguje: Pri CSV chýba veta\./)).toBeInTheDocument();
    expect(card.getByText("Zapísal Tester UAT — Manažér výsledok môže zmeniť.")).toBeInTheDocument();
    expect(card.getByText("Na obrazovke: „FAKT.csv CSV“")).toBeInTheDocument();
    fireEvent.click(card.getByRole("button", { name: "Ukázať snímku" }));
    expect(await card.findByRole("img", { name: "Snímka obrazovky — dôkaz výsledku" })).toHaveAttribute(
      "src",
      "blob:skusac",
    );
    expect(api.fetchBlob).toHaveBeenCalledWith("/skusac/results/res-1/screenshot");
    expect(card.getByText("Tiket DEV-12 je v Plane tiketoch projektu.")).toBeInTheDocument();
  });

  it("says on a card Tester left for a person why, and on one it did not finish what it got to", async () => {
    skusac.getSkusacRun.mockResolvedValue(
      run({
        status: "done",
        current: null,
        results: [
          {
            ...RESULT,
            outcome: "human",
            said: "Karta platí až od 1. 1. 2027.",
            quote: null,
            has_screenshot: false,
            ticket: null,
          },
          {
            ...RESULT,
            id: "res-2",
            item: "Spotreba AI",
            outcome: "unfinished",
            said: "Došiel čas.",
            quote: null,
            has_screenshot: false,
            ticket: null,
          },
        ],
      }),
    );
    render(cards([MAGER]));

    await waitFor(() => expect(badge("Prílohy e-mailu")).toHaveTextContent("Pre človeka"));
    expect(badge("Spotreba AI")).toHaveTextContent("Tester nedokončil");
    expect(await screen.findByText("Pre človeka 1 · Tester nedokončil 1")).toBeInTheDocument();
    fireEvent.click(badge("Prílohy e-mailu"));
    expect(screen.getByText("Tester UAT ju vyskúšať nevie: Karta platí až od 1. 1. 2027.")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Vyskúšané" })).toBeInTheDocument();
    fireEvent.click(badge("Spotreba AI"));
    expect(screen.getByText("Tester UAT ju nedokončil: Došiel čas.")).toBeInTheDocument();
  });

  it("is not shown to a UAT tester, and a tester's cards ask nothing of Tester", async () => {
    render(cards([MAGER], true));

    expect(await screen.findByRole("button", { name: /Prílohy e-mailu/ })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Tester UAT" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Spustiť Testera" })).not.toBeInTheDocument();
    expect(skusac.getSkusacRun).not.toHaveBeenCalled();
  });

  it("says why a run failed or was stopped", () => {
    expect(runSummary(run({ status: "failed", error: "Tester nemôže pokračovať: obraz chýba" }))).toBe(
      "Nepodaril sa: Tester nemôže pokračovať: obraz chýba",
    );
    expect(
      runSummary(run({ status: "stopped", finished_at: null, results: [{ ...RESULT, outcome: "unfinished" }] })),
    ).toBe("Zastavený — výsledky kariet, ktoré stihol, ostávajú: nedokončené 1.");
    // „2 karty“, not „2 kariet“ (DEV-1088 put the number in its Slovak form).
    expect(runSummary(run({ current: null }))).toBe("Pripravuje sa — 2 karty na skúšku.");
  });
});
