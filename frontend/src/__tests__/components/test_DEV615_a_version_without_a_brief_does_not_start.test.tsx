/**
 * DEV-615 — a version with no Zadanie and no ticket does not start: the start stands greyed with the board's sentence.
 *
 * 02.12.2026 Orthodox Typikon 1.2.0 was started 11 s after its founding, with no Zadanie, its tickets put in a minute
 * and a half later. The Staviteľ was sent to read a Zadanie that never existed and reported a fault of NEX Studio
 * Visual; the Manažér could only press „Nahlásiť znova“. Director, on the fix: „Súhlasím“. That the engine refuses
 * such a start is guarded where it is decided (tests/test_a_version_starts_only_with_its_brief.py).
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const api = vi.hoisted(() => ({ postPipelineActionApi: vi.fn() }));
vi.mock("@/services/api/pipeline", () => api);

import StartBuildBar from "@/components/controlCenter/StartBuildBar";
import type { PipelineBoard } from "@/services/api/pipeline";

const HELD =
  "Verzia 1.2.0 nemá zadanie — napíš ho na stránke verzie a ulož tlačidlom „Uložiť Zadanie“, alebo zaraď tiket na " +
  "karte „Plane tikety“ tlačidlom „Zaradiť do verzie“. Potom spusti tvorbu špecifikácie.";

const board = (start_held: string | null) =>
  ({ state: null, available_actions: ["start"], recent_messages: [], start_held }) as unknown as PipelineBoard;

describe("the start of a version without a brief (DEV-615)", () => {
  it("stands greyed and says what the version lacks", () => {
    render(<StartBuildBar board={board(HELD)} versionId="v1" onBoard={vi.fn()} />);

    const start = screen.getByRole("button", { name: "Spustiť tvorbu špecifikácie" });
    expect(start).toBeDisabled();
    expect(start).toHaveAttribute("title", HELD);
    expect(screen.getByRole("note")).toHaveTextContent(HELD);
    fireEvent.click(start);
    expect(api.postPipelineActionApi).not.toHaveBeenCalled();
  });

  it("starts once the version has its brief", () => {
    render(<StartBuildBar board={board(null)} versionId="v1" onBoard={vi.fn()} />);

    expect(screen.getByRole("button", { name: "Spustiť tvorbu špecifikácie" })).toBeEnabled();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });
});
