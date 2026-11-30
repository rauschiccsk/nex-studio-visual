/**
 * Presunúť nápad (DEV-542) — the admin account moves an idea to another account and the idea shows how it moved.
 * 28.11.2026: „nápady tiež sú porozhadzované medzi užívateľmi a nápady sa nedajú presúvať“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { moveIdea, listUsers } = vi.hoisted(() => ({ moveIdea: vi.fn(), listUsers: vi.fn() }));
vi.mock("@/services/api/ideaMove", () => ({ moveIdeaApi: moveIdea }));
vi.mock("@/services/api/users", () => ({ listUsersApi: listUsers }));

import IdeaMove from "@/components/poradca/IdeaMove";

const ZOLTAN = { id: "u-zoltan", username: "zoltan", first_name: "Zoltán", last_name: "Rausch" };

beforeEach(() => {
  moveIdea.mockReset();
  listUsers.mockReset();
  listUsers.mockResolvedValue({ items: [ZOLTAN, { id: "u-alex", username: "alex", first_name: null, last_name: null }] });
});

describe("IdeaMove (DEV-542)", () => {
  it("the admin picks an account and moves the idea", async () => {
    moveIdea.mockResolvedValue({});
    const moved = vi.fn();
    render(<IdeaMove ideaId="i1" moves={[]} canMove onMoved={moved} />);

    fireEvent.click(screen.getByRole("button", { name: "Presunúť rozhovor…" }));
    const select = await screen.findByRole("combobox", { name: "Na konto" });
    expect(screen.getByRole("button", { name: "Presunúť" })).toBeDisabled();
    await screen.findByRole("option", { name: "zoltan (Zoltán Rausch)" });
    fireEvent.change(select, { target: { value: "u-zoltan" } });
    fireEvent.click(screen.getByRole("button", { name: "Presunúť" }));

    await waitFor(() => expect(moved).toHaveBeenCalled());
    expect(moveIdea).toHaveBeenCalledWith("i1", "u-zoltan");
    expect(listUsers).toHaveBeenCalledWith({ is_active: true, limit: 200 });
  });

  it("everyone sees how the idea moved; who is not the admin cannot move it", () => {
    render(
      <IdeaMove
        ideaId="i1"
        moves={[{ from_name: "Zoltán", to_name: "Zoltán Rausch", by_name: "Správca Systému", at: "2026-11-28T20:00:00Z" }]}
        canMove={false}
        onMoved={vi.fn()}
      />,
    );

    expect(screen.getByText(/Zoltán → Zoltán Rausch \(Správca Systému\)/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("a refused move says why and the idea stays", async () => {
    moveIdea.mockRejectedValue(new Error("x"));
    const moved = vi.fn();
    render(<IdeaMove ideaId="i1" moves={[]} canMove onMoved={moved} />);

    fireEvent.click(screen.getByRole("button", { name: "Presunúť rozhovor…" }));
    await screen.findByRole("option", { name: "zoltan (Zoltán Rausch)" });
    fireEvent.change(screen.getByRole("combobox", { name: "Na konto" }), { target: { value: "u-zoltan" } });
    fireEvent.click(screen.getByRole("button", { name: "Presunúť" }));

    expect(await screen.findByText(/Rozhovor sa nepodarilo presunúť/)).toBeInTheDocument();
    expect(moved).not.toHaveBeenCalled();
  });
});
