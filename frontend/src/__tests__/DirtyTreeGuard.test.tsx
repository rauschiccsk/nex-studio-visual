import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { DirtyTreeGuard } from "../components/controlCenter/DirtyTreeGuard";
import { unsavedWords } from "../components/controlCenter/unsavedWords";
import type { GitStatus } from "@/services/api/projects";

const dirty: GitStatus = {
  clean: false,
  dirty_count: 2,
  files: [
    { code: "M", path: "backend/app/config.py" },
    { code: "??", path: "new.txt" },
  ],
  truncated: false,
};

describe("DirtyTreeGuard (v4.0.25 founding preflight)", () => {
  it("shows the count, reveals the file list on demand, and wires commit", () => {
    const onCommit = vi.fn();
    render(<DirtyTreeGuard status={dirty} onCommit={onCommit} onDiscard={vi.fn()} />);

    expect(screen.getByText(/Projekt má 2 zmeny/)).toBeInTheDocument();

    // file list is hidden until toggled
    expect(screen.queryByText("backend/app/config.py")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Zobraziť zmeny" }));
    expect(screen.getByText("backend/app/config.py")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Uložiť ich" }));
    expect(onCommit).toHaveBeenCalledTimes(1);
  });

  it("requires a confirm before discarding (destructive)", () => {
    const onDiscard = vi.fn();
    render(<DirtyTreeGuard status={dirty} onCommit={vi.fn()} onDiscard={onDiscard} />);

    // first click only arms the confirm — nothing is discarded yet
    fireEvent.click(screen.getByRole("button", { name: "Zahodiť" }));
    expect(onDiscard).not.toHaveBeenCalled();

    // the armed confirm button actually discards
    fireEvent.click(screen.getByRole("button", { name: /Naozaj zahodiť 2 zmeny/ }));
    expect(onDiscard).toHaveBeenCalledTimes(1);
  });

  it("DEV-574: the words follow the count — one change, a few, many", () => {
    const one = { ...dirty, dirty_count: 1 };
    const { unmount } = render(<DirtyTreeGuard status={one} onCommit={vi.fn()} onDiscard={vi.fn()} />);
    expect(screen.getByText("Projekt má 1 zmenu, ktorá nebola uložená")).toBeInTheDocument();
    expect(screen.getByText(/Pred založením verzie ju treba vyriešiť/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Zahodiť" }));
    expect(screen.getByRole("button", { name: "Naozaj zahodiť 1 zmenu" })).toBeInTheDocument();
    unmount();

    render(<DirtyTreeGuard status={one} onCommit={vi.fn()} onDiscard={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Uložiť ju" })).toBeInTheDocument();

    expect(unsavedWords(3)).toEqual({ changes: "3 zmeny", which: "ktoré neboli uložené", them: "ich" });
    expect(unsavedWords(4).changes).toBe("4 zmeny");
    expect(unsavedWords(5)).toEqual({ changes: "5 zmien", which: "ktoré neboli uložené", them: "ich" });
    expect(unsavedWords(12).changes).toBe("12 zmien");
  });

  it("several changes read in the plural", () => {
    render(<DirtyTreeGuard status={dirty} onCommit={vi.fn()} onDiscard={vi.fn()} />);
    expect(screen.getByText("Projekt má 2 zmeny, ktoré neboli uložené")).toBeInTheDocument();
    expect(screen.getByText(/Pred založením verzie ich treba vyriešiť/)).toBeInTheDocument();
  });

  it("disables the actions while busy", () => {
    render(<DirtyTreeGuard status={dirty} busy onCommit={vi.fn()} onDiscard={vi.fn()} />);
    expect(screen.getByRole("button", { name: /Ukladám/ })).toBeDisabled();
  });
});
