/**
 * DEV-571 — the build stands on another project of the cockpit: the ticket Poradca prepared („Požiadať <projekt> o
 * doplnenie“), where it stands in that project, and „Pokračovať“ once the project delivered.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { pipeline, navigate } = vi.hoisted(() => ({
  pipeline: { postPipelineActionApi: vi.fn() },
  navigate: vi.fn(),
}));
vi.mock("@/services/api/pipeline", () => pipeline);
vi.mock("react-router-dom", async (original) => ({
  ...(await original<typeof import("react-router-dom")>()),
  useNavigate: () => navigate,
}));

import ProjectWaitBar from "@/components/controlCenter/ProjectWaitBar";
import type { PipelineBoard, ProjectWait } from "@/services/api/pipeline";

const WAIT: ProjectWait = {
  status: "proposed",
  project_name: "NEX DualBook",
  project_slug: "nex-dualbook",
  title: "Popis rozhrania pre NEX Finance: /stock-value",
  identifier: null,
  url: null,
  in_version: null,
  delivered_version: null,
  by_itself: true,
};
const board = (wait: Partial<ProjectWait> | null, actions: string[]) =>
  ({
    available_actions: actions,
    recent_messages: [],
    action_labels: { poziadat_projekt: "Požiadať NEX DualBook o doplnenie", pokracovat: "Pokračovať" },
    project_wait: wait === null ? null : { ...WAIT, ...wait },
  }) as unknown as PipelineBoard;

const draw = (b: PipelineBoard, onBoard = vi.fn()) =>
  render(
    <MemoryRouter>
      <ProjectWaitBar board={b} versionId="v1" onBoard={onBoard} />
    </MemoryRouter>,
  );

beforeEach(() => {
  pipeline.postPipelineActionApi.mockReset().mockResolvedValue(board(null, []));
  navigate.mockReset();
});

describe("the bar of a build that waits on another project", () => {
  it("is not there when the build waits on nothing", () => {
    const { container } = draw(board(null, ["answer"]));

    expect(container).toBeEmptyDOMElement();
  });

  it("offers the prepared ticket by the project's name and files it with one click", async () => {
    const onBoard = vi.fn();
    draw(board({}, ["answer", "poziadat_projekt"]), onBoard);

    expect(screen.getByText("Stavba stojí na projekte NEX DualBook")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Poradca pripravil tiket pre projekt NEX DualBook: „Popis rozhrania pre NEX Finance: /stock-value“. Tlačidlo " +
          "ho založí v projekte NEX DualBook; stavba potom počká, kým bude jeho verzia s týmto tiketom hotová, a " +
          "potom Staviteľ pokračuje sám.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pokračovať" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Požiadať NEX DualBook o doplnenie" }));

    await waitFor(() =>
      expect(pipeline.postPipelineActionApi).toHaveBeenCalledWith("v1", { action: "poziadat_projekt" }),
    );
    await waitFor(() => expect(onBoard).toHaveBeenCalledTimes(1));
  });

  it("while it waits shows the ticket, where it stands and the way to the project's tickets — no button to press", () => {
    draw(
      board({ status: "waiting", identifier: "DEV-12", url: "https://plane.example/dev/12", by_itself: false }, [
        "answer",
      ]),
    );

    expect(screen.getByRole("link", { name: /Tiket DEV-12/ })).toHaveAttribute("href", "https://plane.example/dev/12");
    expect(screen.getByTestId("wait-where")).toHaveTextContent(
      "V projekte NEX DualBook ho na karte „Plane tikety“ zaraď do verzie alebo rýchlej opravy. Keď bude tá verzia " +
        "hotová, stlačíš „Pokračovať“.",
    );
    expect(screen.queryByRole("button", { name: /Založiť tiket/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pokračovať" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Plane tikety projektu NEX DualBook" }));
    expect(navigate).toHaveBeenCalledWith("/projects/nex-dualbook/plane-tikety");
  });

  it("names the version the ticket is in and that the Staviteľ goes on by himself", () => {
    draw(board({ status: "waiting", identifier: "DEV-12", in_version: "0.2.1" }, ["answer"]));

    expect(screen.getByTestId("wait-where")).toHaveTextContent(
      "Tiket je vo verzii 0.2.1 projektu NEX DualBook. Keď bude hotová, Staviteľ pokračuje sám.",
    );
  });

  it("once the project delivered, „Pokračovať“ carries the build on", async () => {
    draw(board({ status: "delivered", identifier: "DEV-12", delivered_version: "0.2.1" }, ["answer", "pokracovat"]));

    expect(screen.getByText("Projekt NEX DualBook dodal, na čo stavba čakala")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Pokračovať" }));

    await waitFor(() => expect(pipeline.postPipelineActionApi).toHaveBeenCalledWith("v1", { action: "pokracovat" }));
  });

  it("a refused click says why and the bar stays", async () => {
    pipeline.postPipelineActionApi.mockRejectedValue(new Error("Plane neodpovedá"));
    draw(board({}, ["answer", "poziadat_projekt"]));

    fireEvent.click(screen.getByRole("button", { name: "Požiadať NEX DualBook o doplnenie" }));

    expect(await screen.findByText(/Tiket sa založiť nepodarilo/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Požiadať NEX DualBook o doplnenie" })).toBeEnabled();
  });
});
