/**
 * DEV-633 — the UAT screen says what is done for each customer and offers the next step, never the test or the
 * acceptance again. DEV-982 — at the top of the cards that replaced Sprievodca.
 *
 * 05.12.2026 NEX Manager 1.8.0: SKIT o.z. was tested (8 of 8) with Sprievodca and accepted; the screen still offered
 * „Skúšať so Sprievodcom — 1.8.0 u SKIT o.z.“ as its main button and „Akceptovať“ in SKIT's row. The Director: „Po
 * vykonaní testu so sprievodcom, naďalej ostáva ponuka otestovať - nevidno, že test je urobený a všetko je v poriadku.
 * … prieči to jasnosti, prehľadnosti a intuitívneho použitia aplikácie.“ — „Súhlasím“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { deploy, changes } = vi.hoisted(() => ({
  deploy: { getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() },
  changes: [] as ((change: { method: string; path: string }) => void)[],
}));
vi.mock("@/services/api/deploy", () => deploy);
vi.mock("nex-shared", async (importOriginal) => ({
  ...(await importOriginal<typeof import("nex-shared")>()),
  onServerChange: (listener: (change: { method: string; path: string }) => void) => {
    changes.push(listener);
    return () => changes.splice(changes.indexOf(listener), 1);
  },
}));

import UatCards from "@/components/deploy/UatCards";
import { uatStanding } from "@/lib/uatTesting";
import type { DeployMatrixRow, UatProgress } from "@/types/deploy";

function customer(id: string, name: string, accepted: string[] = []): DeployMatrixRow {
  return {
    customer_id: id,
    customer_name: name,
    uat_version: "1.8.0",
    uat_url: `https://uat-${id}-manager.int.isnex.eu`,
    accepted_versions: accepted,
    uat_versions_to_test: accepted.includes("1.8.0") ? [] : ["1.8.0"],
  } as unknown as DeployMatrixRow;
}

const SKIT = customer("skit", "SKIT o.z.", ["1.7.0", "1.8.0"]);
const ICC = customer("icc", "ICC s.r.o.", ["1.7.0"]);
const MAGER = customer("mager", "MÁGERSTAV s.r.o.", ["1.7.0"]);

function progress(tested: number, total = 8, broken: string[] = []): UatProgress {
  return {
    version_number: "1.8.0",
    items: [],
    checks: [],
    tested,
    total,
    untested: [],
    broken,
  } as unknown as UatProgress;
}

function section(rows: DeployMatrixRow[], onAccept = vi.fn(), onProd = vi.fn()) {
  const drawn = render(
    <UatCards
      appName="NEX Inbox"
      byTicket={false}
      slug="nex-manager"
      rows={rows}
      onAccept={onAccept}
      onProd={onProd}
    />,
  );
  return { onAccept, onProd, drawn };
}

const offer = () => screen.getByRole("region", { name: /^Skúšky verzie/ });

beforeEach(() => {
  for (const fn of Object.values(deploy)) fn.mockReset();
  changes.length = 0;
  // DEV-694: the customer picked is remembered for the window — each test starts with none.
  window.sessionStorage.clear();
  deploy.getUatGuide.mockResolvedValue({ source: "guide", sections: [], addresses: [], logins: [] });
});

describe("uatStanding", () => {
  it.each([
    ["accepted, whatever was tried", SKIT, progress(5), "accepted"],
    ["every change tried and none broken", ICC, progress(8), "ready"],
    ["every change tried, one does not work", ICC, progress(7, 8, ["Okno na celú obrazovku"]), "testing"],
    ["something still to try", ICC, progress(3), "testing"],
    ["a version with nothing to try", ICC, progress(0, 0), "testing"],
    ["what was tried not known yet", ICC, null, "testing"],
  ])("%s", (_name, row, given, expected) => {
    expect(uatStanding(row, given)).toBe(expected);
  });
});

describe("the top of the cards", () => {
  it("picks first a customer not accepted yet, and names who is accepted in the list", async () => {
    deploy.getUatChecks.mockResolvedValue(progress(0));
    section([SKIT, ICC, MAGER]);

    expect(within(offer()).getByRole("combobox")).toHaveValue("icc");
    await waitFor(() => expect(deploy.getUatChecks).toHaveBeenCalledWith("icc", "1.8.0"));
    const options = within(offer())
      .getAllByRole("option")
      .map((o) => o.textContent);
    expect(options).toEqual(["SKIT o.z. — 1.8.0 ✓ akceptované", "ICC s.r.o. — 1.8.0", "MÁGERSTAV s.r.o. — 1.8.0"]);
  });

  it("picks the customer not accepted also when the rows arrive after the first draw", async () => {
    deploy.getUatChecks.mockResolvedValue(progress(0));
    const { onAccept, onProd, drawn } = section([]);
    drawn.rerender(
      <UatCards
        appName="NEX Inbox"
        byTicket={false}
        slug="nex-manager"
        rows={[SKIT, ICC]}
        onAccept={onAccept}
        onProd={onProd}
      />,
    );

    expect(within(offer()).getByRole("combobox")).toHaveValue("icc");
  });

  it("an accepted customer: done, the next step is PROD, never the acceptance again", async () => {
    deploy.getUatChecks.mockResolvedValue(progress(8));
    const { onProd } = section([SKIT, ICC]);
    fireEvent.change(within(offer()).getByRole("combobox"), { target: { value: "skit" } });

    // The count joins the sentence once what was tried is loaded — waited for, not read at the first draw.
    await waitFor(() =>
      expect(within(offer()).getByRole("status")).toHaveTextContent(
        "✓ Verzia 1.8.0 u SKIT o.z. je akceptovaná — otestované 8 z 8.",
      ),
    );
    fireEvent.click(within(offer()).getByRole("button", { name: "Ďalší krok: nasadiť do PROD" }));
    expect(onProd).toHaveBeenCalledTimes(1);
    expect(within(offer()).queryByRole("button", { name: /^Akceptovať/ })).not.toBeInTheDocument();
  });

  it("everything tried and working, not accepted yet: the main step is to accept", async () => {
    deploy.getUatChecks.mockResolvedValue(progress(8));
    const { onAccept } = section([ICC]);

    await waitFor(() =>
      expect(within(offer()).getByRole("status")).toHaveTextContent(
        "✓ Vo verzii 1.8.0 u ICC s.r.o. je otestované všetko (8 z 8) a nič nehlási chybu.",
      ),
    );
    fireEvent.click(within(offer()).getByRole("button", { name: "Akceptovať — 1.8.0 u ICC s.r.o." }));
    expect(onAccept).toHaveBeenCalledWith(ICC);
    expect(within(offer()).queryByRole("button", { name: "Ďalší krok: nasadiť do PROD" })).not.toBeInTheDocument();
  });

  it("a change that does not work keeps the test, not the acceptance", async () => {
    deploy.getUatChecks.mockResolvedValue(progress(7, 8, ["Okno na celú obrazovku"]));
    section([ICC]);

    await waitFor(() => expect(deploy.getUatChecks).toHaveBeenCalledWith("icc", "1.8.0"));
    expect(within(offer()).queryByRole("status")).not.toBeInTheDocument();
    expect(within(offer()).queryByRole("button", { name: /^Akceptovať/ })).not.toBeInTheDocument();
  });

  it("what is recorded anywhere on the screen changes the next step without reloading the page", async () => {
    deploy.getUatChecks.mockResolvedValue(progress(7));
    section([ICC]);
    await waitFor(() => expect(deploy.getUatChecks).toHaveBeenCalledTimes(1));
    expect(within(offer()).queryByRole("button", { name: /^Akceptovať/ })).not.toBeInTheDocument();

    deploy.getUatChecks.mockResolvedValue(progress(8));
    act(() => {
      for (const listener of [...changes]) listener({ method: "PUT", path: "/customers/icc/uat-checks" });
    });

    expect(await within(offer()).findByRole("button", { name: "Akceptovať — 1.8.0 u ICC s.r.o." })).toBeInTheDocument();
  });

  it("a change at another customer does not ask again", async () => {
    deploy.getUatChecks.mockResolvedValue(progress(7));
    section([ICC]);
    await waitFor(() => expect(deploy.getUatChecks).toHaveBeenCalledTimes(1));

    act(() => {
      for (const listener of [...changes]) listener({ method: "PUT", path: "/customers/mager/uat-checks" });
    });

    expect(deploy.getUatChecks).toHaveBeenCalledTimes(1);
  });

  it("every version the UAT carries counts (DEV-247)", async () => {
    const carries = { ...ICC, uat_versions_to_test: ["1.7.1", "1.8.0"] } as DeployMatrixRow;
    deploy.getUatChecks.mockImplementation((_c: string, v: string) =>
      Promise.resolve(v === "1.7.1" ? { ...progress(1, 2), version_number: "1.7.1" } : progress(8)),
    );
    section([carries]);

    await waitFor(() => expect(deploy.getUatChecks).toHaveBeenCalledWith("icc", "1.7.1"));
    await waitFor(() => expect(deploy.getUatChecks).toHaveBeenCalledWith("icc", "1.8.0"));
    expect(within(offer()).queryByRole("button", { name: /^Akceptovať/ })).not.toBeInTheDocument();
  });
});
