/**
 * DEV-980 — Skúšač UAT on the UAT page: the Manažér starts it for the version in a customer's UAT, follows the card it
 * tries, and reads each card's result with its evidence.
 *
 * 28.12.2026 the Director: „Skúšky UAT robíš ty … chcel by som aby sme to zabudovali do kokpitu … A každý projekt bude
 * testovať sám seba“ — and on the plan of six steps: „schvaľujem“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { deploy, api } = vi.hoisted(() => ({
  deploy: {
    getSkusacRun: vi.fn(),
    startSkusac: vi.fn(),
    stopSkusac: vi.fn(),
    skusacScreenshotPath: (id: string) => `/skusac/results/${id}/screenshot`,
  },
  api: { fetchBlob: vi.fn() },
}));
vi.mock("@/services/api/skusac", () => deploy);
vi.mock("@/services/api", () => api);

import SkusacPanel from "@/components/deploy/SkusacPanel";
import { runSummary, SKUSAC_POLL_MS } from "@/lib/skusac";
import type { DeployMatrixRow, SkusacRun } from "@/types/deploy";

const MAGER = {
  customer_id: "mager",
  customer_name: "MÁGERSTAV s.r.o.",
  uat_version: "2.5.1",
} as DeployMatrixRow;
const NONE = {
  customer_id: "icc",
  customer_name: "ICC s.r.o.",
  uat_version: null,
} as unknown as DeployMatrixRow;

function run(over: Partial<SkusacRun> = {}): SkusacRun {
  return {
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
    steps: [
      {
        card: "Prílohy e-mailu",
        tool: "sign_in",
        target: "admin",
        at: "2026-12-28T21:00:02Z",
      },
    ],
    results: [],
    ...over,
  };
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
  created_at: "2026-12-28T21:02:00Z",
};

beforeEach(() => {
  vi.useRealTimers();
  Object.values(deploy).forEach((f) => typeof f === "function" && "mockReset" in f && f.mockReset());
  api.fetchBlob.mockReset();
});

describe("Skúšač UAT on the UAT page", () => {
  it("offers a start for each customer whose UAT runs a version and starts it", async () => {
    deploy.getSkusacRun.mockResolvedValue(null);
    deploy.startSkusac.mockResolvedValue(run({ status: "queued", current: null, steps: [] }));
    render(<SkusacPanel rows={[MAGER, NONE]} tester={false} />);

    fireEvent.click(await screen.findByRole("button", { name: "Spustiť Skúšača" }));

    expect(deploy.getSkusacRun).toHaveBeenCalledWith("mager", "2.5.1");
    expect(deploy.getSkusacRun).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(deploy.startSkusac).toHaveBeenCalledWith("mager", "2.5.1"));
    expect(await screen.findByText(/^Čaká v rade/)).toBeInTheDocument();
    expect(screen.queryByText(/ICC s\.r\.o\./)).not.toBeInTheDocument();
  });

  it("follows a running run until it ends and lets the Manažér stop it", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    deploy.getSkusacRun.mockResolvedValueOnce(run()).mockResolvedValueOnce(
      run({
        status: "done",
        current: null,
        finished_at: "2026-12-28T21:05:00Z",
        results: [RESULT],
      }),
    );
    deploy.stopSkusac.mockResolvedValue(run());
    render(<SkusacPanel rows={[MAGER]} tester={false} />);

    expect(await screen.findByText("Skúša kartu „Prílohy e-mailu“ (1 z 2).")).toBeInTheDocument();
    expect(screen.getByText("sign_in admin")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Zastaviť Skúšača" }));
    await waitFor(() => expect(deploy.stopSkusac).toHaveBeenCalledWith("run-1"));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(SKUSAC_POLL_MS);
    });
    expect(await screen.findByText(/^Hotovo .*: nefunguje 1\.$/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Spustiť Skúšača znova" })).toBeInTheDocument();
  });

  it("shows each card's result with its words, the quote and the screenshot on request", async () => {
    deploy.getSkusacRun.mockResolvedValue(run({ status: "done", current: null, results: [RESULT] }));
    api.fetchBlob.mockResolvedValue(new Blob(["png"], { type: "image/png" }));
    URL.createObjectURL = vi.fn(() => "blob:skusac");
    URL.revokeObjectURL = vi.fn();
    render(<SkusacPanel rows={[MAGER]} tester={false} />);

    expect(await screen.findByText("Nefunguje")).toBeInTheDocument();
    expect(screen.getByText("Pri CSV chýba veta.")).toBeInTheDocument();
    expect(screen.getByText("Na obrazovke: „FAKT.csv CSV“")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Ukázať snímku" }));
    expect(
      await screen.findByRole("img", {
        name: "Snímka obrazovky — dôkaz výsledku",
      }),
    ).toHaveAttribute("src", "blob:skusac");
    expect(api.fetchBlob).toHaveBeenCalledWith("/skusac/results/res-1/screenshot");
    expect(screen.getByText("Tiket DEV-12 je v Plane tiketoch projektu.")).toBeInTheDocument();
  });

  it("is not shown to a UAT tester", () => {
    const { container } = render(<SkusacPanel rows={[MAGER]} tester />);
    expect(container).toBeEmptyDOMElement();
    expect(deploy.getSkusacRun).not.toHaveBeenCalled();
  });

  it("says why a run failed or was stopped", () => {
    expect(
      runSummary(
        run({
          status: "failed",
          error: "Skúšač nemôže pokračovať: obraz chýba",
        }),
      ),
    ).toBe("Nepodaril sa: Skúšač nemôže pokračovať: obraz chýba");
    expect(
      runSummary(
        run({
          status: "stopped",
          finished_at: null,
          results: [{ ...RESULT, outcome: "unfinished" }],
        }),
      ),
    ).toBe("Zastavený — výsledky kariet, ktoré stihol, ostávajú: nedokončené 1.");
    expect(runSummary(run({ current: null }))).toBe("Pripravuje sa — 2 kariet na skúšku.");
  });
});
