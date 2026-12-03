/**
 * DEV-623 — Dedo's brief shows the DEV tickets it was written from; founding the version hands on what was said
 * about them.
 *
 * 03.12.2026, at the review of the DEV tickets: a version founded from Dedo's brief had no ticket put in, so the
 * cockpit never moved them. Now the brief carries them and the version founded from it solves them — the Manažér sees
 * which before he clicks. Director: „Začni riešiť tretiu príčinu neporiadku.“
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import DedoBriefBar from "@/components/projects/DedoBriefBar";
import {
  getAppKitStatusApi,
  getGitStatusApi,
  getNexsharedStatusApi,
  sendProjectDedoProposalApi,
  type DedoProjectProposal,
} from "@/services/api/projects";

vi.mock("@/services/api/projects", () => ({
  getProjectDedoProposalApi: vi.fn(),
  rejectProjectDedoProposalApi: vi.fn(),
  sendProjectDedoProposalApi: vi.fn(),
  commitGitApi: vi.fn(),
  discardGitApi: vi.fn(),
  getGitStatusApi: vi.fn(),
  getAppKitStatusApi: vi.fn(),
  getNexsharedStatusApi: vi.fn(),
  upgradeAppKitApi: vi.fn(),
  upgradeNexsharedApi: vi.fn(),
}));

function brief(tickets: DedoProjectProposal["tickets"]): DedoProjectProposal {
  return {
    id: "n-1",
    project_id: "p-1",
    content: "NEX Manager 1.8.0 — spúšťaná aplikácia na celú obrazovku.",
    proposed_action: "new_version",
    status: "proposed",
    created_at: "2026-12-03T12:00:00Z",
    proposed_version_number: "1.8.0",
    version_number: "1.8.0",
    unstarted_version_numbers: [],
    tickets,
  };
}

function show(proposal: DedoProjectProposal) {
  const onVersion = vi.fn();
  render(
    <DedoBriefBar projectId="p-1" hasTemplate={false} proposal={proposal} onProposal={vi.fn()} onVersion={onVersion} />,
  );
  return onVersion;
}

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  vi.mocked(getGitStatusApi).mockResolvedValue({ clean: true, files: [] } as never);
  vi.mocked(getAppKitStatusApi).mockResolvedValue({ current: "0.13.0", latest: "0.13.0", behind: 0 } as never);
  vi.mocked(getNexsharedStatusApi).mockResolvedValue({ current: "0.33.0", latest: "0.33.0", behind: 0 } as never);
});

describe("Dedo's brief shows its tickets (DEV-623)", () => {
  it("names each ticket the version will solve, with its link to Plane", () => {
    show(
      brief([
        { identifier: "DEV-541", title: "Okno na celú obrazovku", url: "https://plane.test/DEV-541" },
        { identifier: "DEV-542", title: "Bez odkazu", url: null },
      ]),
    );

    expect(screen.getByText("Zadanie rieši tieto tikety — zaradia sa do verzie spolu s ním:")).toBeInTheDocument();
    const items = within(screen.getByRole("list", { name: "Tikety zadania" })).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual([
      "DEV-541 — Okno na celú obrazovku",
      "DEV-542 — Bez odkazu",
    ]);
    expect(screen.getByRole("link", { name: "DEV-541" })).toHaveAttribute("href", "https://plane.test/DEV-541");
    expect(screen.queryByRole("link", { name: "DEV-542" })).not.toBeInTheDocument();
  });

  it("a brief without tickets says nothing about them", () => {
    show(brief([]));

    expect(screen.queryByRole("list", { name: "Tikety zadania" })).not.toBeInTheDocument();
    expect(screen.queryByText(/Zadanie rieši tieto tikety/)).not.toBeInTheDocument();
  });

  it("founding hands on what was said about the tickets", async () => {
    vi.mocked(sendProjectDedoProposalApi).mockResolvedValue({
      version_id: "v-9",
      warnings: ["Zmena je uložená, ale tiket DEV-541 v Plane sa neposunul: Plane je nedostupný."],
    });
    const onVersion = show(
      brief([{ identifier: "DEV-541", title: "Okno na celú obrazovku", url: "https://plane.test/DEV-541" }]),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Založiť novú verziu" }));

    await waitFor(() =>
      expect(onVersion).toHaveBeenCalledWith("v-9", [
        "Zmena je uložená, ale tiket DEV-541 v Plane sa neposunul: Plane je nedostupný.",
      ]),
    );
  });
});
