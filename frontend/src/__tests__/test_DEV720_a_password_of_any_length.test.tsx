/**
 * DEV-720 — a cockpit account's password has no length limit: only an empty one is refused.
 * The Director: „Už niekoľko krát som žiadal neobedzovať hesla. Zruš obmedzenie, ja sa rozhodnem aké dlhé má byť heslo.“
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const changePasswordApi = vi.hoisted(() => vi.fn());
vi.mock("@/services/api/users", () => ({ changePasswordApi }));
vi.mock("@/store/authStore", () => ({
  useAuthStore: (sel: (s: unknown) => unknown) =>
    sel({ user: { id: "u1", username: "zoltan" }, login: vi.fn() }),
}));

import ChangeOwnPasswordForm from "@/components/auth/ChangeOwnPasswordForm";
import { PASSWORD_MIN_LENGTH } from "@/lib/passwordPolicy";

beforeEach(() => changePasswordApi.mockReset().mockResolvedValue({ id: "u1" }));

function fill(current: string, next: string, again = next) {
  fireEvent.change(screen.getByLabelText(/súčasné/i), { target: { value: current } });
  fireEvent.change(screen.getByLabelText(/^nové heslo/i), { target: { value: next } });
  fireEvent.change(screen.getByLabelText(/znova|zopakuj|potvr/i), { target: { value: again } });
  fireEvent.click(screen.getByRole("button", { name: "Zmeniť heslo" }));
}

describe("a password of any length (DEV-720)", () => {
  it("the cockpit's one rule refuses only an empty password", () => {
    expect(PASSWORD_MIN_LENGTH).toBe(1);
  });

  it("the own password changes to a single character", async () => {
    render(<ChangeOwnPasswordForm />);

    fill("Nex12345", "x");

    await waitFor(() => expect(changePasswordApi).toHaveBeenCalledWith("u1", "x", "Nex12345"));
    expect(screen.queryByText(/aspoň \d+ znak/)).toBeNull();
  });
});
