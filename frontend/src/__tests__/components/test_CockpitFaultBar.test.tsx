/**
 * DEV-549 — the build stopped on a fault of the cockpit: the ticket, where it stands, and „Prečítaj odpoveď v tikete“
 * only once the technical team closed it with its answer.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { pipeline } = vi.hoisted(() => ({
  pipeline: { getCockpitTicketApi: vi.fn(), postPipelineActionApi: vi.fn() },
}));
vi.mock("@/services/api/pipeline", () => pipeline);

import CockpitFaultBar from "@/components/controlCenter/CockpitFaultBar";
import type { PipelineBoard } from "@/services/api/pipeline";

const board = (actions: string[]) =>
  ({
    available_actions: actions,
    recent_messages: [],
    action_labels: { precitat_odpoved: "Prečítaj odpoveď v tikete" },
  }) as unknown as PipelineBoard;
const TICKET = { identifier: "DEV-551", url: "https://plane.example/dev/551", state: "In Progress", answered: false };

beforeEach(() => {
  pipeline.getCockpitTicketApi.mockReset().mockResolvedValue(TICKET);
  pipeline.postPipelineActionApi.mockReset().mockResolvedValue(board([]));
});
afterEach(() => vi.useRealTimers());

describe("the bar of a fault of the cockpit", () => {
  it("is not there when the board does not offer reading the answer", () => {
    const { container } = render(<CockpitFaultBar board={board(["nahlasit_znova"])} versionId="v1" onBoard={vi.fn()} />);

    expect(container).toBeEmptyDOMElement();
    expect(pipeline.getCockpitTicketApi).not.toHaveBeenCalled();
  });

  it("shows the ticket and where it stands, and the button waits for the team's answer", async () => {
    render(<CockpitFaultBar board={board(["precitat_odpoved"])} versionId="v1" onBoard={vi.fn()} />);

    expect(screen.getByText("Vývoj čaká na opravu NEX Studio Visual")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: /Tiket DEV-551/ })).toHaveAttribute("href", TICKET.url);
    expect(screen.getByTestId("ticket-state")).toHaveTextContent("stojí v stĺpci „In Progress“");
    expect(screen.getByRole("button", { name: "Prečítaj odpoveď v tikete" })).toBeDisabled();
    expect(screen.getByText("Tlačidlo sa zapne, keď tím tiket uzavrie s odpoveďou.")).toBeInTheDocument();
  });

  it("once answered, the button reads the answer and the build goes on", async () => {
    pipeline.getCockpitTicketApi.mockResolvedValue({ ...TICKET, state: "Done", answered: true });
    const onBoard = vi.fn();
    render(<CockpitFaultBar board={board(["precitat_odpoved"])} versionId="v1" onBoard={onBoard} />);

    const button = screen.getByRole("button", { name: "Prečítaj odpoveď v tikete" });
    await waitFor(() => expect(button).toBeEnabled());
    expect(screen.getByTestId("ticket-state")).toHaveTextContent("stojí v stĺpci „Done“ — tím odpovedal");
    fireEvent.click(button);

    await waitFor(() =>
      expect(pipeline.postPipelineActionApi).toHaveBeenCalledWith("v1", { action: "precitat_odpoved" }),
    );
    expect(onBoard).toHaveBeenCalled();
  });

  it("asks Plane again every half a minute — the button comes on by itself", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    pipeline.getCockpitTicketApi
      .mockResolvedValueOnce(TICKET)
      .mockResolvedValue({ ...TICKET, state: "Done", answered: true });
    render(<CockpitFaultBar board={board(["precitat_odpoved"])} versionId="v1" onBoard={vi.fn()} />);
    const button = screen.getByRole("button", { name: "Prečítaj odpoveď v tikete" });
    await screen.findByRole("link", { name: /Tiket DEV-551/ });
    expect(button).toBeDisabled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });

    await waitFor(() => expect(button).toBeEnabled());
  });

  it("says when Plane did not tell where the ticket stands", async () => {
    pipeline.getCockpitTicketApi.mockResolvedValue({ ...TICKET, state: null, problem: "Plane neodpovedá." });
    render(<CockpitFaultBar board={board(["precitat_odpoved"])} versionId="v1" onBoard={vi.fn()} />);

    expect(await screen.findByTestId("ticket-state")).toHaveTextContent("stav sa nepodarilo zistiť: Plane neodpovedá.");
  });
});
