/**
 * DEV-651 — an adoption that deployed is said in the row as a success, in the colour of success; one whose deploy
 * failed stays red. „✓ Nasadené“ of a plain deploy takes the same colour of success.
 *
 * 07.12.2026, NEX Manager for ANDROS s.r.o.: „Inštalácia prevzatá a verzia 1.9.0 nasadená.“ stood in red — the dialog
 * handed one sentence and the page put it into the row's error. Director: „pozri snímok“; on the ticket: „Súhlasím“.
 */
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { adoptInstance, getAdoptionPreview, getDeployMatrix } from "@/services/api/deploy";
import type { DeployMatrix } from "@/types/deploy";

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => vi.fn() };
});
vi.mock("@/services/api/deploy", () => ({
  getInstallationDrift: vi.fn(() => new Promise(() => {})),
  getDeployMatrix: vi.fn(),
  getDeployProgress: vi.fn(() => Promise.resolve({ bezi: false, krok: null, trva_sekund: 0, krok_trva_sekund: 0 })),
  deployCustomer: vi.fn(),
  acceptCustomerUat: vi.fn(),
  uatLaunch: vi.fn(),
  getAdoptionPreview: vi.fn(),
  adoptInstance: vi.fn(),
}));
const contextMock = { selectedProject: { slug: "nex-manager", name: "NEX Manager" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const MATRIX = {
  project_slug: "nex-manager",
  auth_mode: "password",
  verified_versions: ["1.9.0"],
  deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
  can_accept: true,
  can_deploy_prod: true,
  can_deploy: true,
  rows: [
    {
      customer_id: "andros",
      customer_name: "ANDROS s.r.o.",
      customer_slug: "andros",
      subdomain: "andros",
      uat_version: "1.9.0",
      prod_version: null,
      uat_last_attempt_failed: false,
      prod_last_attempt_failed: false,
      uat_last_deploy_at: null,
      uat_last_deploy_detail: null,
      uat_last_deploy_warnings: [],
      prod_last_deploy_at: null,
      prod_last_deploy_detail: null,
      prod_last_deploy_warnings: [],
      uat_last_deploy_information: [],
      prod_last_deploy_information: [],
      accepted_versions: ["1.9.0"],
      uat_url: null,
      prod_url: null,
    },
  ],
} as unknown as DeployMatrix;
const PREVIEW = {
  instance_dir: "/opt/customers/andros/nex-manager",
  exists: true,
  already_ours: false,
  set_aside: [["docker-compose.yml", "docker-compose.yml.pre-nex-studio"]],
  untouched: [],
  running_containers: ["andros-manager-backend"],
  carried_over: [],
  blocking: [],
  confirmation_phrase: "andros/nex-manager",
  can_adopt: true,
};

async function adopt() {
  render(<DeployMatrixPage environment="prod" />);
  fireEvent.click(await screen.findByRole("button", { name: "Prevziať inštaláciu…" }));
  await userEvent.type(await screen.findByLabelText(/odpíš/i), "andros/nex-manager");
  await userEvent.click(screen.getByRole("button", { name: "Prevziať a nasadiť 1.9.0" }));
}

beforeEach(() => {
  vi.mocked(getDeployMatrix).mockReset().mockResolvedValue(MATRIX);
  vi.mocked(getAdoptionPreview).mockReset().mockResolvedValue(PREVIEW as never);
});

describe("the row after an adoption", () => {
  it("⚠️ says an adoption that deployed in the colour of success, not as an error", async () => {
    vi.mocked(adoptInstance).mockReset().mockResolvedValue({ ok: true, event: { detail: null }, url: null, warnings: [] } as never);
    await adopt();

    const said = await screen.findByText("✓ Inštalácia prevzatá a verzia 1.9.0 nasadená.");
    expect(said.className).toContain("text-[var(--color-state-success-fg)]");
    expect(said.className).not.toContain("error");
  });

  it("keeps a failed deploy behind the adoption red", async () => {
    vi.mocked(adoptInstance)
      .mockReset()
      .mockResolvedValue({ ok: false, event: { detail: "backend neodpovedá" }, url: null, warnings: [] } as never);
    await adopt();

    const said = await screen.findByText("Prevzatie prebehlo, ale nasadenie zlyhalo — backend neodpovedá.");
    expect(said.className).toContain("text-[var(--color-state-error-fg)]");
    expect(screen.queryByText(/✓ Inštalácia prevzatá/)).toBeNull();
  });

  it("„✓ Nasadené“ of a plain deploy takes the same colour of success", () => {
    const page = readFileSync(resolve(SRC, "components/deploy/DeployMatrixPage.tsx"), "utf8");
    expect(page).toContain('? "text-[var(--color-state-success-fg)]"\n                              : "text-[var(--color-state-error-fg)]"');
    expect(page).not.toMatch(/text-emerald-\d{3}/);
  });
});
