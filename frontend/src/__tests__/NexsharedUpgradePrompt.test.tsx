import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { NexsharedUpgradePrompt } from "../components/controlCenter/NexsharedUpgradePrompt";
import type { NexsharedStatus } from "@/services/api/projects";
import { NOT_DESCRIBED } from "../components/controlCenter/UpgradeReleaseNotes";

const status: NexsharedStatus = {
  current: "0.11.0",
  latest: "0.15.0",
  behind: 2,
  up_to_date: false,
  changelog: [
    {
      version: "0.15.0",
      body: "- `[vzhľad]` slovenské labely",
      manager: null,
      changes_behavior: "unknown",
      app_adds: null,
      technical: "- `[vzhľad]` slovenské labely",
    },
  ],
  frontends: [{ directory: "frontend", label: "Aplikácia", current: "0.11.0" }],
};

describe("NexsharedUpgradePrompt (#3 auto-notify)", () => {
  it("shows the version gap + behind badge + changelog and wires the actions", () => {
    const onUpgrade = vi.fn();
    const onStay = vi.fn();
    render(<NexsharedUpgradePrompt status={status} onUpgrade={onUpgrade} onStay={onStay} />);

    expect(screen.getByText("2 verzie pozadu")).toBeInTheDocument();
    expect(screen.getByText(/slovenské labely/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Povýšiť na v0.15.0" }));
    expect(onUpgrade).toHaveBeenCalledWith("0.15.0");

    fireEvent.click(screen.getByRole("button", { name: "Ostať na v0.11.0" }));
    expect(onStay).toHaveBeenCalledTimes(1);
  });

  it("names the version of each frontend of a Web project and says both move together (DEV-161)", () => {
    const web: NexsharedStatus = {
      ...status,
      current: "0.11.0",
      frontends: [
        { directory: "frontend", label: "Administrácia", current: "0.14.0" },
        { directory: "web", label: "Web", current: "0.11.0" },
      ],
    };
    render(<NexsharedUpgradePrompt status={web} onUpgrade={vi.fn()} onStay={vi.fn()} />);

    const items = screen.getAllByRole("listitem").map((item) => item.textContent);
    expect(items).toEqual(["Administrácia v0.14.0", "Web v0.11.0"]);
    expect(screen.getByText("Povýšenie zmení všetky naraz.")).toBeInTheDocument();
  });

  it("does not list a single frontend", () => {
    render(<NexsharedUpgradePrompt status={status} onUpgrade={vi.fn()} onStay={vi.fn()} />);
    expect(screen.queryByRole("listitem")).toBeNull();
    expect(screen.queryByText("Povýšenie zmení všetky naraz.")).toBeNull();
  });

  it("disables the actions while busy", () => {
    render(<NexsharedUpgradePrompt status={status} busy onUpgrade={vi.fn()} onStay={vi.fn()} />);
    expect(screen.getByRole("button", { name: /Povyšujem/ })).toBeDisabled();
  });

  // DEV-1330 — nex-app-kit 0.42.3 → 0.43.0 of NEX Legal Watch, as the library wrote it for the Manažér.
  const legalWatch: NexsharedStatus = {
    ...status,
    current: "0.42.3",
    latest: "0.43.0",
    behind: 1,
    changelog: [
      {
        version: "0.43.0",
        body: "Pre Manažéra: …",
        manager: "Sprievodca vie vysvetliť, čo znamená pojem v aplikácii, a prehľad Sprievodcu ukáže prejdené kroky.",
        changes_behavior: "yes",
        app_adds: "vlastné pojmy pre Sprievodcu",
        technical: "- `[nové]` `[API]` Katalóg má nové `terms` (migrácia `kit_0010`).",
      },
    ],
    summary: {
      changes_behavior: true,
      undescribed: [],
      app_adds: [{ version: "0.43.0", text: "vlastné pojmy pre Sprievodcu" }],
    },
  };

  it("tells the Manažér in his words what the upgrade brings and folds the technical text away (DEV-1330)", () => {
    render(<NexsharedUpgradePrompt status={legalWatch} onUpgrade={vi.fn()} onStay={vi.fn()} />);

    expect(screen.getByText(/Sprievodca vie vysvetliť, čo znamená pojem/)).toBeInTheDocument();
    expect(screen.getByText("Mení správanie: áno · Aplikácia doplní: vlastné pojmy pre Sprievodcu")).toBeInTheDocument();
    expect(screen.getByText(/Mení správanie aplikácie:/).textContent).toBe("Mení správanie aplikácie: áno");
    expect(screen.getByText("Aplikácia doplní: vlastné pojmy pre Sprievodcu")).toBeInTheDocument();
    const technical = screen.getByText(/kit_0010/);
    const details = technical.closest("details");
    expect(details).not.toBeNull();
    expect(details?.open).toBe(false);
    expect(details?.querySelector("summary")?.textContent).toBe("Podrobnosti pre vývojára");
    expect(screen.queryByText(/Pre Manažéra:/)).toBeNull();
  });

  it("says a release the library did not describe for the Manažér and shows its technical text", () => {
    render(<NexsharedUpgradePrompt status={status} onUpgrade={vi.fn()} onStay={vi.fn()} />);

    expect(screen.getByText(NOT_DESCRIBED)).toBeInTheDocument();
    expect(screen.getByText(/slovenské labely/).closest("details")).toBeNull();
  });
});
