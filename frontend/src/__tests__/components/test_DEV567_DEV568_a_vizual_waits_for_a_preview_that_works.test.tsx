/**
 * DEV-567 — a live preview that answers its app with an error is said as such, in a human sentence with Vite's own
 * words apart, offers to start it again, and the vizuál is not approved over it.
 * DEV-568 — the message with the link to the Vizuál and the list of what to check in it waits for a preview that runs.
 *
 * 30.11.2026 NEX DualBook 0.2.0: the preview answered „Cannot find package '/app/node_modules/@babel/core/index.js'“
 * for an hour; the strip said „Náhľad sa pripravuje dlhšie než zvyčajne“ while the conversation already had the list
 * and „Vizuál je pripravený — otvor si ho“. Director: „Tvorba náhladu je pravdepodobne zaseknutý. Okrem toho zoznam čo
 * treba pozrieť vo vizuály vypisuje skôr než je vizuál hotový“.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import ApproveBar from "@/components/controlCenter/ApproveBar";
import ConversationThread from "@/components/controlCenter/ConversationThread";
import LivePreviewBar from "@/components/controlCenter/LivePreviewBar";
import { vizualPreviewStanding } from "@/lib/vizualPreviewReady";
import type { PipelineBoard, PipelineMessage, VizualPreview } from "@/services/api/pipeline";

vi.mock("react-router-dom", async (importOriginal) => ({
  ...(await importOriginal<typeof import("react-router-dom")>()),
  useNavigate: () => vi.fn(),
}));

const VITE = "Cannot find package '/app/node_modules/@babel/core/index.js' imported from /app/node_modules/x.js";
const BOARD = {
  state: { current_stage: "vizual", status: "awaiting_manazer" },
  vizual_url: "https://vizual-nex-dualbook.isnex.eu",
  available_actions: ["schvalit", "restart_preview"],
} as unknown as PipelineBoard;
const FAILING: VizualPreview = { needed: true, state: "failing", url: null, reason: VITE };
const WAITS =
  "Vizuál sa ešte pripravuje — odkaz a zoznam toho, čo v ňom skontrolovať, sa ukážu tu, keď živý náhľad naozaj beží.";
const DOWN =
  "Živý náhľad Vizuálu teraz nebeží — spusti ho znova v pruhu „Živý náhľad“. Odkaz a zoznam toho, čo v ňom skontrolovať, sa ukážu tu, keď náhľad naozaj beží.";

describe("a failing preview (DEV-567)", () => {
  it("says in a human sentence that it fails, Vite's words apart, and starts it again on a click — no link", () => {
    const onRestart = vi.fn();
    render(<LivePreviewBar board={BOARD} preview={FAILING} onRestart={onRestart} />);

    expect(screen.getByText("Živý náhľad hlási chybu a sám sa z nej nespamätá — spusti ho znova.")).toBeInTheDocument();
    expect(screen.getByText(VITE)).toBeInTheDocument();
    expect(screen.queryByText(/pripravuje/)).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Spustiť náhľad znova/ }));
    expect(onRestart).toHaveBeenCalledTimes(1);
  });

  it("the vizuál is not approved over it, and the bar says why", () => {
    render(<ApproveBar board={BOARD} versionId="v1" onBoard={vi.fn()} previewFailing />);

    expect(
      screen.getByText(
        "Živý náhľad hlási chybu — spusti ho znova tlačidlom „Spustiť náhľad znova“, pozri si ho a potom vizuál schváľ.",
      ),
    ).toBeInTheDocument();
    const approve = screen.getAllByRole("button").filter((b) => /schváliť/i.test(b.textContent ?? ""));
    expect(approve.length).toBeGreaterThan(0);
    for (const button of approve) expect(button).toBeDisabled();
  });
});

function announcement(): PipelineMessage {
  return {
    id: "m9",
    version_id: "v1",
    stage: "vizual",
    author: "system",
    recipient: "manazer",
    kind: "notification",
    content: "Vizuál je pripravený — otvor si ho: https://vizual-nex-dualbook.isnex.eu",
    status: "delivered",
    payload: {
      phase: "vizual",
      vizual_url: "https://vizual-nex-dualbook.isnex.eu",
      vizual_checklist: {
        round: "first",
        items: [{ screen: "Príručka", action: "Otvor položku Príručka.", expected: "Písaný návod k aplikácii." }],
        not_verifiable: [],
      },
    },
    created_at: "2026-11-30T15:15:00Z",
    seq: 9,
  };
}

describe("the list of what to check waits for the preview (DEV-568)", () => {
  it("while the preview does not run, says that the link and the list come — neither is there", () => {
    render(
      <ConversationThread messages={[announcement()]} activity={[]} working={false} versionId="v1" preview="preparing" />,
    );

    expect(screen.getByText(WAITS)).toBeInTheDocument();
    expect(screen.queryByText(/Vizuál je pripravený/)).toBeNull();
    expect(screen.queryByText(/Otvor položku Príručka/)).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("once the preview runs, the link and the list are there", () => {
    render(<ConversationThread messages={[announcement()]} activity={[]} working={false} versionId="v1" preview="ready" />);

    expect(screen.getByText(/Vizuál je pripravený/)).toBeInTheDocument();
    expect(screen.getByText(/Otvor položku Príručka/)).toBeInTheDocument();
    expect(screen.queryByText(WAITS)).toBeNull();
  });

  it("a message without the Vizuál's link is never held", () => {
    const other = { ...announcement(), payload: { phase: "vizual" }, content: "Staviteľ upravil vizuál." };
    render(<ConversationThread messages={[other]} activity={[]} working={false} versionId="v1" preview="preparing" />);

    expect(screen.getByText("Staviteľ upravil vizuál.")).toBeInTheDocument();
  });

  // DEV-875 — 23.12.2026: the strip said the preview fails and offered to start it again, while the conversation below
  // said „Vizuál sa ešte pripravuje“. Two parts of one screen contradicted each other.
  it("while the preview is down, the conversation sends to the strip that starts it again — never „pripravuje“", () => {
    render(<ConversationThread messages={[announcement()]} activity={[]} working={false} versionId="v1" preview="down" />);

    expect(screen.getByText(DOWN)).toBeInTheDocument();
    expect(screen.queryByText(/pripravuje/)).toBeNull();
    expect(screen.queryByText(/Vizuál je pripravený/)).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });
});

describe("when the Riadiace centrum lets the link and the list stand (DEV-568, DEV-875)", () => {
  const running: VizualPreview = { needed: true, state: "running", url: "https://x", reason: null };
  it.each([
    ["outside the Vizuál", "programovanie", null, "ready"],
    ["a preview that runs", "vizual", running, "ready"],
    ["the mockup is the preview", "vizual", { ...running, needed: false, state: "not_needed" } as VizualPreview, "ready"],
    ["a preview not asked yet", "vizual", null, "preparing"],
    ["a preview still preparing", "vizual", { ...running, state: "starting" } as VizualPreview, "preparing"],
    ["a failing preview", "vizual", FAILING, "down"],
    ["a stopped preview", "vizual", { ...running, state: "stopped" } as VizualPreview, "down"],
    ["a missing preview", "vizual", { ...running, state: "missing" } as VizualPreview, "down"],
  ])("%s → %s", (_what, stage, preview, standing) => {
    expect(vizualPreviewStanding(stage, preview)).toBe(standing);
  });
});
