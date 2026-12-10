/**
 * DEV-703 — a project that will not be developed for a long time is archived and brought back with one click.
 *
 * 09.12.2026 the Director: „…aby sa dali označiť aplikácie, ktoré dlhšiu dobu nebudeme vyvíjať. … aby zbytočne
 * neskomplikovali nás zoznam aplikácii…“ The project page archives (asked once more, greyed with the reason while it
 * cannot) and brings back; the project list folds the archived away under „Archív“; pickers of work leave them out.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter } from "react-router-dom";

const api = vi.hoisted(() => ({
  listProjectsApi: vi.fn(),
  getProjectArchiveApi: vi.fn(),
  archiveProjectApi: vi.fn(),
  restoreProjectApi: vi.fn(),
}));
vi.mock("@/services/api/projects", () => api);
vi.mock("@/services/api/versions", () => ({ listVersions: vi.fn().mockResolvedValue([]) }));
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (sel: (s: unknown) => unknown) =>
    sel({ selectedProject: null, setSelectedProject: vi.fn(), setSelectedVersion: vi.fn() }),
}));
vi.mock("@/components/project/AdoptProjectDialog", () => ({ default: () => null }));

import ProjectArchiveControl from "@/components/project/ProjectArchiveControl";
import ProjectsPage from "@/pages/ProjectsPage";
import { ARCHIVE_WHAT_HAPPENS, ARCHIVED_NOTE, workable } from "@/lib/projectArchive";

const project = (name: string, status: "active" | "archived" | "paused") => ({
  id: `id-${name}`,
  name,
  slug: name.toLowerCase().replace(/ /g, "-"),
  status,
  type: "standard",
  created_by: "u1",
});

beforeEach(() => {
  vi.clearAllMocks();
});

describe("the project page archives and brings back (DEV-703)", () => {
  it("asks once more, says what happens, and archives on yes", async () => {
    api.getProjectArchiveApi.mockResolvedValue({ archived: false, refusal: null });
    api.archiveProjectApi.mockResolvedValue({ archived: true, refusal: null });
    const changed = vi.fn();
    render(<ProjectArchiveControl projectId="p1" projectName="NEX ProductCatalogs" onChanged={changed} />);

    fireEvent.click(await screen.findByRole("button", { name: "Archivovať" }));
    const asked = screen.getByRole("alertdialog", { name: "Archivovať projekt" });
    expect(asked).toHaveTextContent("Archivovať projekt NEX ProductCatalogs?");
    expect(asked).toHaveTextContent(ARCHIVE_WHAT_HAPPENS);
    fireEvent.click(within(asked).getByRole("button", { name: "Zrušiť" }));
    expect(api.archiveProjectApi).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Archivovať" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Archivovať" }));

    await waitFor(() => expect(changed).toHaveBeenCalledWith("archived"));
    expect(api.archiveProjectApi).toHaveBeenCalledWith("p1");
    expect(await screen.findByText(ARCHIVED_NOTE)).toBeInTheDocument();
  });

  it("is greyed with the reason while an agent works on it", async () => {
    const reason = "Na verzii 0.2.0 práve pracuje agent — archivovať projekt môžeš, keď práca skončí alebo ju pozastavíš.";
    api.getProjectArchiveApi.mockResolvedValue({ archived: false, refusal: reason });
    render(<ProjectArchiveControl projectId="p1" projectName="NEX Inbox" onChanged={vi.fn()} />);

    const button = await screen.findByRole("button", { name: "Archivovať" });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("title", reason);
    expect(screen.getByText(reason)).toBeInTheDocument();
  });

  it("brings an archived project back with one click", async () => {
    api.getProjectArchiveApi.mockResolvedValue({ archived: true, refusal: null });
    api.restoreProjectApi.mockResolvedValue({ archived: false, refusal: null });
    const changed = vi.fn();
    render(<ProjectArchiveControl projectId="p1" projectName="NEX ProductCatalogs" onChanged={changed} />);

    expect(await screen.findByText(ARCHIVED_NOTE)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Vrátiť z archívu" }));

    await waitFor(() => expect(changed).toHaveBeenCalledWith("active"));
    expect(api.restoreProjectApi).toHaveBeenCalledWith("p1");
  });
});

describe("the project list folds the archived away (DEV-703)", () => {
  it("the active and paused above, the archived under a folded „Archív (N)“", async () => {
    api.listProjectsApi.mockResolvedValue({
      items: [project("NEX Inbox", "active"), project("NEX Shopify", "archived"), project("NEX Legal Watch", "paused")],
      total: 3,
    });
    render(
      <MemoryRouter>
        <ProjectsPage />
      </MemoryRouter>,
    );

    await screen.findByText("NEX Inbox");
    expect(screen.getByText("NEX Legal Watch")).toBeInTheDocument();
    expect(screen.queryByText("NEX Shopify")).toBeNull();
    const fold = within(screen.getByRole("region", { name: "Archív" })).getByRole("button", { name: /Archív \(1\)/ });
    expect(fold).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(fold);

    expect(fold).toHaveAttribute("aria-expanded", "true");
    expect(within(screen.getByRole("region", { name: "Archív" })).getByText("NEX Shopify")).toBeInTheDocument();
  });

  it("with nothing archived there is no fold", async () => {
    api.listProjectsApi.mockResolvedValue({ items: [project("NEX Inbox", "active")], total: 1 });
    render(
      <MemoryRouter>
        <ProjectsPage />
      </MemoryRouter>,
    );

    await screen.findByText("NEX Inbox");
    expect(screen.queryByRole("region", { name: "Archív" })).toBeNull();
  });
});

describe("pickers of work leave the archived out (DEV-703)", () => {
  it("keeps the active and the paused", () => {
    const items = [project("A", "active"), project("B", "archived"), project("C", "paused")];

    expect(workable(items).map((p) => p.name)).toEqual(["A", "C"]);
  });
});
