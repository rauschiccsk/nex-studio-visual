/**
 * DEV-718 — a project's abbreviation and colour are data of the project, the same on every screen.
 * 10.12.2026 the Director: „Karty projektu chcem mať farebné prehľadné …“ — on the proposal: „Súhlasím“.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const api = vi.hoisted(() => ({
  updateProjectApi: vi.fn(),
  getProjectCreatePresetsApi: vi.fn(),
  getAppKitStatusApi: vi.fn(),
  upgradeAppKitApi: vi.fn(),
  commitAppKitApi: vi.fn(),
  getProjectBrandsApi: vi.fn(),
}));
vi.mock("@/services/api/projects", () => api);

import ProjectBadge from "@/components/project/ProjectBadge";
import ProjectSettingsSection from "@/components/project/ProjectSettingsSection";
import { forgetProjectBrands } from "@/hooks/useProjectBrands";
import { brandOf, PROJECT_COLOURS } from "@/lib/projectBrand";
import type { ProjectRead } from "@/types";

const PROJECT = {
  id: "p1",
  name: "NEX Inbox",
  slug: "nex-inbox",
  type: "standard",
  auth_mode: "token",
  description: "",
  status: "active",
  abbreviation: "NIB",
  color: "category-2",
  backend_port: 10200,
  frontend_port: 10201,
  db_port: 10202,
  repo_url: null,
  source_path: "/opt/projects/nex-inbox",
  kb_path: null,
  guardian_enabled: false,
  setup_warnings: [],
  custom_development_enabled: false,
  template: null,
  languages: ["sk"],
  created_by: "u1",
} as unknown as ProjectRead;

beforeEach(() => {
  Object.values(api).forEach((f) => f.mockReset());
  forgetProjectBrands();
  api.getProjectCreatePresetsApi.mockResolvedValue({ languages: [], default_languages: ["sk"] });
  api.getProjectBrandsApi.mockResolvedValue([]);
  api.updateProjectApi.mockImplementation(async (_id: string, payload: object) => ({ ...PROJECT, ...payload }));
});

describe("the brand of a project (DEV-718)", () => {
  it("is its own abbreviation and colour; without them the name's initials and one colour from the slug", () => {
    expect(brandOf({ slug: "nex-inbox", name: "NEX Inbox", abbreviation: "NIB", color: "category-2" })).toMatchObject({
      abbreviation: "NIB",
      colour: "category-2",
    });
    const fallback = brandOf({ slug: "nex-team-calendar", name: "NEX Team Calendar" });
    expect(fallback.abbreviation).toBe("NTC");
    expect(PROJECT_COLOURS).toContain(fallback.colour);
    expect(brandOf({ slug: "nex-team-calendar", name: "NEX Team Calendar" }).colour).toBe(fallback.colour);
  });

  it("the badge shows the shared answer of every project the person sees", async () => {
    api.getProjectBrandsApi.mockResolvedValue([{ slug: "nex-manager", name: "NEX Manager", abbreviation: "NMG", color: "category-4" }]);

    render(<ProjectBadge slug="nex-manager" name="NEX Manager" />);

    await waitFor(() => expect(screen.getByTitle("NEX Manager")).toHaveTextContent("NMG"));
    expect(screen.getByTitle("NEX Manager").className).toContain("category-4");
  });

  it("the project's settings change the abbreviation and the colour, and every screen asks again", async () => {
    render(<ProjectSettingsSection project={PROJECT} canEdit onSaved={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: /upraviť/i }));
    fireEvent.change(screen.getByLabelText("Skratka"), { target: { value: "nbx" } });
    fireEvent.click(screen.getByRole("radio", { name: "Farba 5" }));
    await waitFor(() => expect(api.getProjectBrandsApi).toHaveBeenCalled()); // the badges asked once on their own
    const asked = api.getProjectBrandsApi.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: /uložiť/i }));

    await waitFor(() => expect(api.updateProjectApi).toHaveBeenCalledWith("p1", { abbreviation: "NBX", color: "category-5" }));
    await waitFor(() => expect(api.getProjectBrandsApi.mock.calls.length).toBeGreaterThan(asked));
  });

  it("an unchanged abbreviation and colour are not sent", async () => {
    render(<ProjectSettingsSection project={PROJECT} canEdit onSaved={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: /upraviť/i }));
    fireEvent.change(screen.getByLabelText("Názov"), { target: { value: "NEX Inbox 2" } });
    fireEvent.click(screen.getByRole("button", { name: /uložiť/i }));

    await waitFor(() => expect(api.updateProjectApi).toHaveBeenCalledWith("p1", { name: "NEX Inbox 2" }));
  });
});
