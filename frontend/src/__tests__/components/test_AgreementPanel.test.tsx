/**
 * DEV-540 — the admin switches the agreement of the Staviteľ and Poradca per account; the learners keep deciding one
 * by one (Director 21.11.2026 for the fast path it replaces: „pre Tibora a Nazara chcem zatiaľ ponechať terajší
 * spôsob“).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { api } = vi.hoisted(() => ({ api: { listAgreementAccountsApi: vi.fn(), setAgreementApi: vi.fn() } }));
vi.mock("@/services/api/agreement", () => api);

import AgreementPanel from "@/components/settings/AgreementPanel";

const ADMIN = { id: "u1", username: "admin", name: "Mária Manažérová", on: true };
const LEARNER = { id: "u2", username: "tibor", name: "Tibor Technický", on: false };

beforeEach(() => {
  api.listAgreementAccountsApi.mockReset().mockResolvedValue([ADMIN, LEARNER]);
  api.setAgreementApi.mockReset();
});

describe("the agreement per account", () => {
  it("shows each account's switch and says what the agreement does", async () => {
    render(<AgreementPanel />);

    expect(await screen.findByRole("checkbox", { name: "Dohoda Staviteľa a Poradcu pre konto admin" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Dohoda Staviteľa a Poradcu pre konto tibor" })).not.toBeChecked();
    expect(screen.getByRole("heading", { name: "Dohoda Staviteľa a Poradcu" })).toBeInTheDocument();
    expect(screen.getByText(/Ty rozhoduješ len to, čo smie rozhodnúť iba Manažér/)).toBeInTheDocument();
  });

  it("switching an account saves it and shows what the server kept", async () => {
    api.setAgreementApi.mockResolvedValue({ ...LEARNER, on: true });
    render(<AgreementPanel />);

    fireEvent.click(await screen.findByRole("checkbox", { name: "Dohoda Staviteľa a Poradcu pre konto tibor" }));

    expect(api.setAgreementApi).toHaveBeenCalledWith("u2", true);
    // The box is there at once, ticked only when the server's answer came back — waited for, not read right away.
    await waitFor(() =>
      expect(screen.getByRole("checkbox", { name: "Dohoda Staviteľa a Poradcu pre konto tibor" })).toBeChecked(),
    );
  });
});
