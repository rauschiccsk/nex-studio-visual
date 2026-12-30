/**
 * DEV-492 — the page of a fast fix that has not started: the tickets put into it and „Spustiť rýchlu opravu“.
 *
 * Director 22.11.2026: „Treba mať jednotný postup a to najprv verzia a potom priradzovanie tiketov.“ A fast fix is
 * founded first, takes its tickets and starts on its page — without a ticket it does not.
 * DEV-1109 — Director 30.12.2026: „Pri zakladaní novej verzie, je nepohodlné skákať z Verzie do Plane tiketov zaradiť
 * tam tikety a potom naspäť do Verzie.“ The open tickets no version solves yet are offered right above „Spustiť rýchlu
 * opravu“ with „Zaradiť“ — the fix is assembled and started on one screen, while the backend still takes tickets into it.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import type { PlaneTicket } from "@/services/api/planeTickets";

const { listTickets, postAction, navigate, listPlane, putInto } = vi.hoisted(() => ({
  listTickets: vi.fn(),
  postAction: vi.fn(),
  navigate: vi.fn(),
  listPlane: vi.fn(),
  putInto: vi.fn(),
}));
vi.mock("@/services/api/versions", () => ({ listVersionTicketsApi: listTickets }));
vi.mock("@/services/api/pipeline", () => ({ postPipelineActionApi: postAction }));
vi.mock("@/services/api/planeTickets", () => ({ listProjectPlaneTicketsApi: listPlane, putTicketIntoVersionApi: putInto }));
vi.mock("react-router-dom", async (orig) => ({
  ...(await orig<Record<string, unknown>>()),
  useNavigate: () => navigate,
}));

import FastFixTickets from "@/components/version/FastFixTickets";
import { ApiError } from "@/services/api";
import type { Version } from "@/types/version";

const FIX = { id: "v-fix", version_number: "1.1.1", status: "planned", fast_fix: true } as Version;
const TICKET = { identifier: "DEV-489", title: "Karta neukáže výsledok", url: "http://plane.test/489" };
const NO_TICKET =
  "Rýchla oprava ešte nemá zaradený žiadny tiket — zaraď ho na karte „Plane tikety“ tlačidlom „Zaradiť do verzie“.";
const NO_TICKET_PICK_BELOW =
  "Rýchla oprava ešte nemá zaradený žiadny tiket — vyber ho nižšie medzi nezaradenými tiketmi a stlač „Zaradiť“.";

function ticket(n: number, over: Partial<PlaneTicket> = {}): PlaneTicket {
  return {
    issue_id: `i${n}`,
    identifier: `DEV-${n}`,
    title: `Tiket ${n}`,
    state: "Todo",
    closed: false,
    doer: "Andros Dedo",
    url: `http://plane.test/${n}`,
    text: "",
    fix_version: null,
    in_version: null,
    ...over,
  };
}

/** The „Plane tikety“ source as the backend answers — the fix among the versions a ticket may still go into. */
function plane(tickets: PlaneTicket[], openVersions = [{ id: "v-fix", version_number: "1.1.1", fast_fix: true }]) {
  return { project_id: "p-1", project_name: "Orthodox Hermenia", module: "Orthodox Hermenia", tickets, open_versions: openVersions };
}

const offer = () => screen.findByRole("region", { name: "Nezaradené tikety projektu" });

beforeEach(() => {
  vi.clearAllMocks();
  postAction.mockResolvedValue({});
  listPlane.mockResolvedValue(plane([]));
});

describe("FastFixTickets", () => {
  it("lists the tickets put in and starts the fix from them, then opens the Riadiace centrum", async () => {
    listTickets.mockResolvedValue([TICKET]);
    render(<FastFixTickets slug="orthodox-hermenia" version={FIX} canStart />);

    expect(await screen.findByRole("link", { name: /DEV-489/ })).toHaveAttribute("href", "http://plane.test/489");
    expect(screen.getByText("Karta neukáže výsledok")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Spustiť rýchlu opravu" }));

    await waitFor(() => expect(postAction).toHaveBeenCalledWith("v-fix", { action: "start" }));
    expect(navigate).toHaveBeenCalledWith("/riadiace-centrum");
  });

  it("without a ticket it does not start and says to pick one right below — not on another tab (DEV-1109)", async () => {
    listTickets.mockResolvedValue([]);
    render(<FastFixTickets slug="orthodox-hermenia" version={FIX} canStart />);

    expect(await screen.findByText(NO_TICKET_PICK_BELOW)).toBeInTheDocument();
    const start = screen.getByRole("button", { name: "Spustiť rýchlu opravu" });
    expect(start).toBeDisabled();
    expect(start).toHaveAttribute("title", NO_TICKET_PICK_BELOW);
    fireEvent.click(start);
    expect(postAction).not.toHaveBeenCalled();
    expect(await offer()).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Zaradiť tikety/ })).not.toBeInTheDocument();
  });

  it("a refusal from the engine stays on the page in words", async () => {
    // The tickets arrive a moment later, as under load — the start is disabled until then (23.11.2026: clicked too early).
    listTickets.mockImplementation(() => new Promise((resolve) => setTimeout(() => resolve([TICKET]), 50)));
    postAction.mockRejectedValue(new ApiError(409, "Conflict", { detail: "Stavba tejto verzie už bola spustená." }));
    render(<FastFixTickets slug="orthodox-hermenia" version={FIX} canStart />);

    expect(await screen.findByRole("link", { name: /DEV-489/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Spustiť rýchlu opravu" }));

    expect(await screen.findByText(/Stavba tejto verzie už bola spustená/)).toBeInTheDocument();
    expect(navigate).not.toHaveBeenCalled();
  });

  it("someone who may not operate the project sees the tickets without the start and without the offer", async () => {
    listTickets.mockResolvedValue([TICKET]);
    listPlane.mockResolvedValue(plane([ticket(12)]));
    render(<FastFixTickets slug="orthodox-hermenia" version={FIX} canStart={false} />);

    expect(await screen.findByText("Karta neukáže výsledok")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Spustiť rýchlu opravu" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Nezaradené tikety projektu" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Zaradiť" })).not.toBeInTheDocument();
  });
});

describe("FastFixTickets — the open tickets are put in right above the start (DEV-1109)", () => {
  it("offers only the open tickets no version solves yet, with their column and who does them", async () => {
    listTickets.mockResolvedValue([TICKET]);
    listPlane.mockResolvedValue(
      plane([
        ticket(12, { title: "Faktúra sa nespracuje", state: "In Progress", doer: "Máger Dedo" }),
        ticket(11, { in_version: "v1.2.0" }),
        ticket(10, { fix_version: "v1.1.0" }),
      ]),
    );
    render(<FastFixTickets slug="orthodox-hermenia" version={FIX} canStart />);

    const list = await offer();
    expect(await within(list).findByRole("checkbox", { name: /DEV-12/ })).toBeInTheDocument();
    expect(within(list).getByRole("link", { name: /DEV-12/ })).toHaveAttribute("href", "http://plane.test/12");
    expect(within(list).getByText("Faktúra sa nespracuje")).toBeInTheDocument();
    expect(within(list).getByText("In Progress")).toBeInTheDocument();
    expect(within(list).getByText("Máger Dedo")).toBeInTheDocument();
    expect(within(list).queryByText(/DEV-11/)).not.toBeInTheDocument();
    expect(within(list).queryByText(/DEV-10/)).not.toBeInTheDocument();
    expect(listPlane).toHaveBeenCalledWith("orthodox-hermenia", false);
  });

  it("„Zaradiť“ puts each picked ticket in by the path of „Zaradiť do verzie“ and reads both lists again", async () => {
    listTickets.mockResolvedValueOnce([]).mockResolvedValue([{ identifier: "DEV-12", title: "Tiket 12", url: "u" }]);
    listPlane.mockResolvedValueOnce(plane([ticket(12), ticket(13)])).mockResolvedValue(plane([ticket(13)]));
    putInto.mockResolvedValue({ issue_id: "i12", identifier: "DEV-12", version_number: "1.1.1", plane_warning: null });
    render(<FastFixTickets slug="orthodox-hermenia" version={FIX} canStart />);

    const put = within(await offer()).getByRole("button", { name: "Zaradiť" });
    expect(put).toBeDisabled();
    fireEvent.click(await screen.findByRole("checkbox", { name: /DEV-12/ }));
    expect(put).toBeEnabled();
    fireEvent.click(put);

    await waitFor(() => expect(putInto).toHaveBeenCalledWith("orthodox-hermenia", "i12", "v-fix"));
    expect(putInto).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Tiket DEV-12 je zaradený do rýchlej opravy v1.1.1.")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("checkbox", { name: /DEV-12/ })).not.toBeInTheDocument());
    expect(screen.getByRole("link", { name: /DEV-12/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Spustiť rýchlu opravu" })).toBeEnabled();
    expect(listTickets).toHaveBeenCalledTimes(2);
  });

  it("a ticket Plane did not move and a refused ticket are said in words; the others go in", async () => {
    listTickets.mockResolvedValue([]);
    listPlane.mockResolvedValue(plane([ticket(12), ticket(13)]));
    putInto
      .mockResolvedValueOnce({
        issue_id: "i12",
        identifier: "DEV-12",
        version_number: "1.1.1",
        plane_warning: "Zmena je uložená, ale tiket DEV-12 v Plane sa neposunul: Plane neodpovedá.",
      })
      .mockRejectedValueOnce(new ApiError(409, "Conflict", { detail: "Tiket DEV-13 už rieši verzia v1.2.0." }));
    render(<FastFixTickets slug="orthodox-hermenia" version={FIX} canStart />);

    fireEvent.click(await screen.findByRole("checkbox", { name: /DEV-12/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: /DEV-13/ }));
    fireEvent.click(screen.getByRole("button", { name: "Zaradiť" }));

    expect(await screen.findByText(/DEV-12 v Plane sa neposunul: Plane neodpovedá/)).toBeInTheDocument();
    expect(screen.getByText("Zaradenie tiketu DEV-13 zlyhalo — Tiket DEV-13 už rieši verzia v1.2.0.")).toBeInTheDocument();
    expect(putInto).toHaveBeenCalledTimes(2);
  });

  it("a fix the backend no longer takes tickets into is offered none — the way to the tab stays", async () => {
    listTickets.mockResolvedValue([]);
    listPlane.mockResolvedValue(plane([ticket(12)], [{ id: "v-200", version_number: "2.0.0", fast_fix: false }]));
    render(<FastFixTickets slug="orthodox-hermenia" version={FIX} canStart />);

    expect(await screen.findByText(NO_TICKET)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("region", { name: "Nezaradené tikety projektu" })).not.toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Zaradiť" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Zaradiť tikety/ }));
    expect(navigate).toHaveBeenCalledWith("/projects/orthodox-hermenia/plane-tikety");
  });
});
