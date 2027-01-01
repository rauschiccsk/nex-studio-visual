/**
 * LibraryUpgradeOffers — the upgrades of nex-shared and nex-app-kit offered where a version is founded from the
 * technical team's brief (DEV-379). A failure must be SEEN: an upgrade whose pin could not be committed used to dismiss
 * the prompt and report the library up to date while the tree it had just dirtied went unnoticed.
 *
 * Moved here from the test of „Nová verzia“ (DEV-1329): that page takes the upgrades with the version it founds, the
 * brief's bar still offers them one by one.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "@testing-library/jest-dom/vitest";

import LibraryUpgradeOffers from "@/components/controlCenter/LibraryUpgradeOffers";
import { ApiError } from "@/services/api";
import type { AppKitStatus, NexsharedStatus } from "@/services/api/projects";

const { getNexsharedStatusApiMock, upgradeNexsharedApiMock, getAppKitStatusApiMock, upgradeAppKitApiMock } = vi.hoisted(
  () => ({
    getNexsharedStatusApiMock: vi.fn(),
    upgradeNexsharedApiMock: vi.fn(),
    getAppKitStatusApiMock: vi.fn(),
    upgradeAppKitApiMock: vi.fn(),
  }),
);

vi.mock("@/services/api/projects", () => ({
  getNexsharedStatusApi: getNexsharedStatusApiMock,
  upgradeNexsharedApi: upgradeNexsharedApiMock,
  getAppKitStatusApi: getAppKitStatusApiMock,
  upgradeAppKitApi: upgradeAppKitApiMock,
}));

const behindNexshared: NexsharedStatus = {
  current: "0.18.0",
  latest: "0.19.0",
  behind: 1,
  up_to_date: false,
  changelog: [{ version: "0.19.0", body: "Nové tokeny.", changes_behavior: "unknown", technical: "Nové tokeny." }],
  frontends: [{ directory: "frontend", label: "Aplikácia", current: "0.18.0" }],
};

const behindKit: AppKitStatus = {
  current: "0.3.0",
  latest: "0.4.0",
  behind: 1,
  up_to_date: false,
  changelog: [
    { version: "0.4.0", body: "Nová záložka v Nastaveniach.", changes_behavior: "unknown", technical: "Nová záložka v Nastaveniach." },
  ],
  parts: [
    { name: "frontend", label: "Rám (frontend)", current: "0.3.0" },
    { name: "server", label: "Server", current: "0.3.0" },
  ],
  languages_known: [],
  languages_from: { sk: "0.14.1", hu: "0.14.1", en: "0.15.0" },
};

const afterwards = vi.fn();

function offers(props: { hasTemplate?: boolean; clean?: boolean } = {}) {
  return (
    <LibraryUpgradeOffers
      projectId="p1"
      hasTemplate={props.hasTemplate ?? false}
      clean={props.clean ?? true}
      afterwards={afterwards}
    />
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  afterwards.mockResolvedValue(undefined);
  getNexsharedStatusApiMock.mockResolvedValue({ ...behindNexshared, behind: 0, up_to_date: true, changelog: [] });
});

describe("LibraryUpgradeOffers — nex-shared upgrade tells the truth about committed", () => {
  beforeEach(() => {
    getNexsharedStatusApiMock.mockResolvedValue(behindNexshared);
  });

  it("reports a written-but-unsaved pin and lets the caller re-check the tree instead of claiming up to date", async () => {
    upgradeNexsharedApiMock.mockResolvedValue({ upgraded: true, target_version: "0.19.0", committed: false });

    render(offers());
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.19\.0/i }));

    expect(await screen.findByText(/nepodarilo sa ho uložiť/i)).toBeInTheDocument();
    await waitFor(() => expect(afterwards).toHaveBeenCalledTimes(1));
  });

  it("drops the unsaved-pin note once the tree is clean again (the commit saved the pin)", async () => {
    upgradeNexsharedApiMock.mockResolvedValue({ upgraded: true, target_version: "0.19.0", committed: false });

    const { rerender } = render(offers());
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.19\.0/i }));
    expect(await screen.findByText(/nepodarilo sa ho uložiť/i)).toBeInTheDocument();

    rerender(offers({ clean: false }));
    expect(screen.getByText(/nepodarilo sa ho uložiť/i)).toBeInTheDocument();
    rerender(offers({ clean: true }));

    await waitFor(() => expect(screen.queryByText(/nepodarilo sa ho uložiť/i)).not.toBeInTheDocument());
  });

  it("dismisses the prompt only when the pin was really committed", async () => {
    upgradeNexsharedApiMock.mockResolvedValue({ upgraded: true, target_version: "0.19.0", committed: true });

    render(offers());
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.19\.0/i }));

    await waitFor(() => expect(screen.queryByText(/K dispozícii je novší nex-shared/i)).not.toBeInTheDocument());
    expect(screen.queryByText(/nepodarilo sa ho uložiť/i)).not.toBeInTheDocument();
    // Even the happy path re-reads the tree — the commit could have left something behind.
    await waitFor(() => expect(afterwards).toHaveBeenCalledTimes(1));
  });

  it("renders a rejected upgrade instead of swallowing it", async () => {
    upgradeNexsharedApiMock.mockRejectedValue(new ApiError(400, "chýba nex-shared pin"));

    render(offers());
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.19\.0/i }));

    expect(await screen.findByText(/Povýšenie nex-shared na v0\.19\.0 zlyhalo/i)).toBeInTheDocument();
    // Still offered — the Manažér can retry or stay.
    expect(screen.getByRole("button", { name: /povýšiť na v0\.19\.0/i })).toBeEnabled();
  });
});

describe("LibraryUpgradeOffers — nex-app-kit of a project on an app template (DEV-253)", () => {
  beforeEach(() => {
    getAppKitStatusApiMock.mockResolvedValue(behindKit);
  });

  it("offers the newest kit with both sides and what it brings, and moves it on the click", async () => {
    upgradeAppKitApiMock.mockResolvedValue({ upgraded: true, target_version: "0.4.0", committed: true });

    render(offers({ hasTemplate: true }));

    expect(await screen.findByText("K dispozícii je novšia šablóna aplikácie")).toBeInTheDocument();
    expect(screen.getByText("Rám (frontend)")).toBeInTheDocument();
    expect(screen.getByText("Server")).toBeInTheDocument();
    expect(screen.getByText("Povýšenie zmení oba naraz.")).toBeInTheDocument();
    expect(screen.getByText("Nová záložka v Nastaveniach.")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /povýšiť na v0\.4\.0/i }));

    expect(upgradeAppKitApiMock).toHaveBeenCalledWith("p1", "0.4.0");
    await waitFor(() => expect(screen.queryByText("K dispozícii je novšia šablóna aplikácie")).not.toBeInTheDocument());
    await waitFor(() => expect(afterwards).toHaveBeenCalledTimes(1));
  });

  it("says a failed kit upgrade in its own words and keeps the offer", async () => {
    upgradeAppKitApiMock.mockRejectedValue(new ApiError(400, "Rám ani server sa nezmenili."));

    render(offers({ hasTemplate: true }));
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.4\.0/i }));

    expect(await screen.findByText(/Povýšenie šablóny aplikácie na v0\.4\.0 zlyhalo/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /povýšiť na v0\.4\.0/i })).toBeEnabled();
  });

  it("drops the note of a written-but-unsaved kit once the tree is clean again", async () => {
    upgradeAppKitApiMock.mockResolvedValue({ upgraded: true, target_version: "0.4.0", committed: false });

    const { rerender } = render(offers({ hasTemplate: true }));
    await userEvent.click(await screen.findByRole("button", { name: /povýšiť na v0\.4\.0/i }));
    expect(await screen.findByText(/nepodarilo sa ho uložiť/i)).toBeInTheDocument();

    rerender(offers({ hasTemplate: true, clean: false }));
    rerender(offers({ hasTemplate: true, clean: true }));

    await waitFor(() => expect(screen.queryByText(/nepodarilo sa ho uložiť/i)).not.toBeInTheDocument());
  });

  it("„Ostať“ keeps the kit and hides the offer", async () => {
    render(offers({ hasTemplate: true }));
    await userEvent.click(await screen.findByRole("button", { name: "Ostať na v0.3.0" }));

    expect(screen.queryByText("K dispozícii je novšia šablóna aplikácie")).not.toBeInTheDocument();
    expect(upgradeAppKitApiMock).not.toHaveBeenCalled();
  });

  it("shows the kit's offer before nex-shared's when both are behind", async () => {
    getNexsharedStatusApiMock.mockResolvedValue(behindNexshared);

    render(offers({ hasTemplate: true }));

    const kitTitle = await screen.findByText("K dispozícii je novšia šablóna aplikácie");
    const nexTitle = await screen.findByText("K dispozícii je novší nex-shared");
    expect(kitTitle.compareDocumentPosition(nexTitle) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("a project without a template is not asked about the kit at all", async () => {
    render(offers());
    await waitFor(() => expect(getNexsharedStatusApiMock).toHaveBeenCalled());

    expect(getAppKitStatusApiMock).not.toHaveBeenCalled();
    expect(screen.queryByText("K dispozícii je novšia šablóna aplikácie")).not.toBeInTheDocument();
  });
});
