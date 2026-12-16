/**
 * DEV-769 — a „UAT tester“ account gets its own window: the projects running in UAT and the UAT tab of the one picked.
 * The cockpit's pages, strips and terminals are never drawn for it — each would ask the backend for what a tester may not
 * see. Director 16.12.2026: „Súhlasím, založ tikety a začni rolou UAT tester.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { projects } = vi.hoisted(() => ({ projects: { listProjectsApi: vi.fn() } }));
vi.mock("@/services/api/projects", () => projects);
vi.mock("@/components/deploy/DeployMatrixPage", () => ({
  default: ({ environment }: { environment: string }) => <p>záložka {environment}</p>,
}));
vi.mock("@/components/layout/AppLayout", () => ({ default: () => <p>okno kokpitu</p> }));
vi.mock("@/hooks/useBackendVersion", () => ({ useBackendVersion: () => "5.43.0" }));

import AccountLayout from "@/components/layout/AccountLayout";
import { TESTER_ROLE } from "@/components/layout/UatTesterLayout";
import UatTesterPage, { NOTHING_ON_UAT } from "@/pages/UatTesterPage";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useAuthStore } from "@/store/authStore";

const KNOWLEDGE = { slug: "nex-knowledge", name: "NEX Knowledge" };
const FINANCE = { slug: "nex-finance", name: "NEX Finance" };

function page(items: { slug: string; name: string }[]) {
  projects.listProjectsApi.mockResolvedValue({ items, total: items.length, skip: 0, limit: 100 });
}

beforeEach(() => {
  projects.listProjectsApi.mockReset();
  useActiveContextStore.setState({ selectedProject: null });
  useAuthStore.setState({ token: "t", user: { id: "t1", username: "dedo", email: "d@example.com", role: "shu", uat_tester: true } as never });
});

describe("the window of an account", () => {
  it("a tester gets the UAT tests and its card says what it is", async () => {
    page([KNOWLEDGE]);
    render(
      <MemoryRouter>
        <AccountLayout />
      </MemoryRouter>,
    );

    expect(await screen.findByRole("button", { name: "NEX Knowledge" })).toBeInTheDocument();
    expect(screen.getByText(TESTER_ROLE)).toBeInTheDocument();
    expect(screen.queryByText("okno kokpitu")).toBeNull();
  });

  it("everyone else gets the cockpit", () => {
    useAuthStore.setState({ user: { id: "m1", username: "manazer", email: "m@example.com", role: "ri", uat_tester: false } as never });
    render(
      <MemoryRouter>
        <AccountLayout />
      </MemoryRouter>,
    );

    expect(screen.getByText("okno kokpitu")).toBeInTheDocument();
    expect(projects.listProjectsApi).not.toHaveBeenCalled();
  });
});

describe("the page of a tester", () => {
  it("lists the projects running in UAT and opens the UAT tab of the one picked", async () => {
    page([KNOWLEDGE, FINANCE]);
    render(<UatTesterPage />);

    const finance = await screen.findByRole("button", { name: "NEX Finance" });
    expect(screen.getByText("Vyber projekt, ktorý ideš skúšať.")).toBeInTheDocument();
    expect(screen.queryByText("záložka uat")).toBeNull();
    fireEvent.click(finance);

    expect(await screen.findByText("záložka uat")).toBeInTheDocument();
    expect(finance).toHaveAttribute("aria-pressed", "true");
    expect(useActiveContextStore.getState().selectedProject).toEqual(FINANCE);
  });

  it("a project pinned before that no longer runs in UAT is not opened", async () => {
    useActiveContextStore.setState({ selectedProject: { slug: "nex-dualbook", name: "DualBook" } });
    page([KNOWLEDGE]);
    render(<UatTesterPage />);

    expect(await screen.findByRole("button", { name: "NEX Knowledge" })).toBeInTheDocument();
    expect(screen.queryByText("záložka uat")).toBeNull();
  });

  it("says when nothing runs in UAT", async () => {
    page([]);
    render(<UatTesterPage />);

    expect(await screen.findByText(NOTHING_ON_UAT)).toBeInTheDocument();
    expect(screen.queryByText("Vyber projekt, ktorý ideš skúšať.")).toBeNull();
  });
});
