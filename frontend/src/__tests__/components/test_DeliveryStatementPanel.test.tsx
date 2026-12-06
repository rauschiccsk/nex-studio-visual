/**
 * DEV-50 — the delivered-token statement in Náklady: what a version delivered, what is left out and why, the work
 * kind, the amount, what the agent's work cost per 1 000 tokens — and „Vydať súpis“ only when it can be issued.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "@testing-library/jest-dom/vitest";

import DeliveryStatementPanel from "@/components/costs/DeliveryStatementPanel";
import {
  downloadStatementCsv,
  getDeliveryStatement,
  issueDeliveryStatement,
  setWorkKind,
  type DeliveryStatementView,
} from "@/services/api/deliveryStatements";
import { fullText } from "@/__tests__/fullText";

vi.mock("@/services/api/deliveryStatements", () => ({
  getDeliveryStatement: vi.fn(),
  issueDeliveryStatement: vi.fn(),
  setWorkKind: vi.fn(),
  downloadStatementCsv: vi.fn(),
}));

function view(over: Partial<DeliveryStatementView["preview"]> = {}, issued: DeliveryStatementView["issued"] = []) {
  return {
    preview: {
      version_number: "1.6.0",
      blocked: null,
      work_kind: "change",
      base_sha: "4f71c9cfeb59aaaa",
      delivered_sha: "ec28fb9ab8d3bbbb",
      delivered_source: "verifikacia",
      delivered_source_label: "stav, na ktorom prešla Verifikácia",
      tokenizer: "o200k_base (tiktoken 0.14.0)",
      code: { tokens: 23717, lines: 1828, kilotokens: "23.8" },
      tests: { tokens: 18912, lines: 1410, kilotokens: "19.0" },
      docs: { tokens: 38795, lines: 1537, kilotokens: "38.8" },
      code_and_tests_kilotokens: "42.7",
      files: [
        { path: "backend/app/inbox.py", kind: "kod", excluded: null, lines: 10, tokens: 120, kilotokens: "0.2" },
        {
          path: "docs/specs/versions/v1.6.0/customer-requirements.md",
          kind: null,
          excluded: "Zadanie — napísal ho zákazník",
          lines: 43,
          tokens: 0,
          kilotokens: "0.0",
        },
      ],
      rate_code: "4.0000",
      rate_docs: "1.5000",
      amount_code_eur: "170.52",
      amount_docs_eur: "58.19",
      amount_eur: "228.71",
      cannot_issue: [],
      calibration: { eur_code: 125.62, eur_docs: 63.78, per_1k_code: 2.95, per_1k_docs: 1.64, complete: true },
      version_category: "request",
      discounts: { request: "0", bug: "100", gift: "100" },
      settings_discounts: { request: "0", bug: "100", gift: "100" },
      discounts_own: { request: false, bug: false, gift: false },
      lines: [],
      tasks: [],
      full_eur: null,
      ...over,
    },
    issued,
    rate_changes: [],
    discount_changes: [],
  } as DeliveryStatementView;
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("Statement of delivered tokens", () => {
  it("shows delivered code, tests and documentation, rates, the amount and the agent's work cost", async () => {
    vi.mocked(getDeliveryStatement).mockResolvedValue(view());

    render(<DeliveryStatementPanel versionId="v-160" />);

    expect(await screen.findByTestId("statement-amount")).toHaveTextContent("Suma: 228,71 €");
    expect(screen.getByTestId("statement-amount-code")).toHaveTextContent("170,52 €");
    expect(screen.getByTestId("statement-amount-docs")).toHaveTextContent("58,19 €");
    expect(screen.getByText(/stav, na ktorom prešla Verifikácia/)).toBeInTheDocument();
    // DEV-263: tokens in kT as the server rounds them, no count of source lines.
    expect(screen.getByText(fullText(/kód 23,8 kT, skúšky 19,0 kT/))).toBeInTheDocument();
    expect(screen.getByText("42,7 kT")).toBeInTheDocument();
    expect(screen.getByText("38,8 kT")).toBeInTheDocument();
    expect(screen.queryByText("Riadkov")).not.toBeInTheDocument();
    expect(screen.getByText(/meria o200k_base \(tiktoken 0\.14\.0\)/)).toBeInTheDocument();
    expect(screen.getByTestId("statement-calibration")).toHaveTextContent("2,95 € na kT");
    expect(screen.getByRole("button", { name: "Vydať súpis" })).toBeEnabled();
  });

  it("⚠️ files that are not counted are shown with the reason", async () => {
    vi.mocked(getDeliveryStatement).mockResolvedValue(view());
    render(<DeliveryStatementPanel versionId="v-160" />);

    await userEvent.click(await screen.findByRole("button", { name: /1 rátaných, 1 vynechaných/ }));

    expect(screen.getByTestId("statement-files")).toHaveTextContent("neráta sa — Zadanie — napísal ho zákazník");
  });

  it("⚠️ a quick fix without a set kind cannot be issued and it offers to set one", async () => {
    vi.mocked(getDeliveryStatement).mockResolvedValue(
      view({
        work_kind: null,
        amount_code_eur: null,
        amount_docs_eur: null,
        amount_eur: null,
        cannot_issue: ["Pri rýchlej oprave treba určiť … kokpit to nehádá."],
      }),
    );
    vi.mocked(setWorkKind).mockResolvedValue({ work_kind: "fix" });
    render(<DeliveryStatementPanel versionId="v-151" />);

    expect(await screen.findByText(/kokpit to nehádá/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Vydať súpis" })).toBeDisabled();
    expect(screen.getByTestId("statement-amount-code")).toHaveTextContent("—");

    await userEvent.click(screen.getByRole("button", { name: "Oprava chyby v dodanom kóde" }));
    await waitFor(() => expect(setWorkKind).toHaveBeenCalledWith("v-151", "fix"));
    expect(getDeliveryStatement).toHaveBeenCalledTimes(2);
  });

  it("a quick fix may be decided as a gift and a gift says so, with the other two kinds to change to (DEV-118)", async () => {
    // Director 14.10.2026: „BUG - oprava, GIFT - Dar, a požiadavka zákazníka.“
    vi.mocked(getDeliveryStatement)
      .mockResolvedValueOnce(view({ work_kind: null, cannot_issue: ["Pri rýchlej oprave treba určiť … kokpit to nehádá."] }))
      .mockResolvedValue(view({ work_kind: "gift", version_category: "gift" }));
    vi.mocked(setWorkKind).mockResolvedValue({ work_kind: "gift" });
    render(<DeliveryStatementPanel versionId="v-151" />);

    await userEvent.click(await screen.findByRole("button", { name: "Dar — pozornosť ICC" }));

    await waitFor(() => expect(setWorkKind).toHaveBeenCalledWith("v-151", "gift"));
    expect(await screen.findByRole("button", { name: "Zmeniť na: Oprava chyby v dodanom kóde" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Zmeniť na: Zmena alebo nová práca" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Zmeniť na: Dar — pozornosť ICC" })).not.toBeInTheDocument();
  });

  it("a bug fix in delivered code is a warranty fix — 0 € with the full value it had (DEV-75)", async () => {
    const line = {
      category: "bug" as const,
      kind: "code" as const,
      tasked: true,
      label: "Oprava chyby — kód a skúšky",
      lines: 12,
      tokens: 47_435,
      kilotokens: "47.5",
      rate: "2.0000",
      full_eur: "94.87",
      discount_pct: "100.00",
      discount_label: "záručná oprava",
      discount_eur: "94.87",
      amount_eur: "0.00",
      tasks: [{ label: "21.1.1", title: "Zaokrúhlenie", lines: 12, tokens: 47_435, kilotokens: "47.5" }],
    };
    const fix = { work_kind: "fix" as const, version_category: "bug" as const, full_eur: "94.87", lines: [line] };
    vi.mocked(getDeliveryStatement).mockResolvedValue(
      view({ ...fix, amount_code_eur: "0.00", amount_docs_eur: "0.00", amount_eur: "0.00" }),
    );
    render(<DeliveryStatementPanel versionId="v-151" />);

    expect(await screen.findByTestId("statement-amount")).toHaveTextContent("Suma: 0,00 €plná hodnota 94,87 €, zľava 94,87 €");
    expect(screen.getByTestId("statement-line")).toHaveTextContent("−94,87 €100 % · záručná oprava");
  });

  it("issues the statement and the issued one can be downloaded", async () => {
    const issued = {
      id: "s-1",
      created_at: "2026-10-10T12:30:00Z",
      work_kind: "change" as const,
      base_sha: "a",
      delivered_sha: "b",
      delivered_source: "verifikacia",
      tokenizer: "o200k_base (tiktoken 0.14.0)",
      tokens_code: 23717,
      tokens_tests: 18912,
      tokens_docs: 38795,
      rate_code: "4.0000",
      rate_docs: "1.5000",
      amount_code_eur: "170.52",
      amount_docs_eur: "58.19",
      amount_eur: "228.71",
      replaces_id: null,
      replaced_at: null,
      lines: null,
      kilotokens: "81.5",
    };
    vi.mocked(getDeliveryStatement).mockResolvedValueOnce(view()).mockResolvedValue(view({}, [issued]));
    vi.mocked(issueDeliveryStatement).mockResolvedValue(issued);
    render(<DeliveryStatementPanel versionId="v-160" />);

    await userEvent.click(await screen.findByRole("button", { name: "Vydať súpis" }));
    await waitFor(() => expect(issueDeliveryStatement).toHaveBeenCalledWith("v-160", undefined));

    await userEvent.click(await screen.findByRole("button", { name: /Stiahnuť CSV/ }));
    expect(downloadStatementCsv).toHaveBeenCalledWith("s-1", "supis-1.6.0.csv");
    expect(screen.getByTestId("issued-statement")).toHaveTextContent("platný");
    expect(screen.getByTestId("issued-statement")).toHaveTextContent("81,5 kT · 228,71 €");
  });

  it("a version that is not finished yet only says why there is no statement", async () => {
    vi.mocked(getDeliveryStatement).mockResolvedValue(
      view({ blocked: "Verzia ešte nie je hotová — súpis sa robí z dodanej verzie.", code: null }),
    );
    render(<DeliveryStatementPanel versionId="v-170" />);

    expect(await screen.findByText(/Verzia ešte nie je hotová/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Vydať súpis" })).not.toBeInTheDocument();
  });

  describe("one version — one valid statement (DEV-54)", () => {
    const valid = {
      id: "s-2",
      created_at: "2026-10-10T13:47:36Z",
      work_kind: "change" as const,
      base_sha: "a",
      delivered_sha: "b",
      delivered_source: "verifikacia",
      tokenizer: "o200k_base (tiktoken 0.14.0)",
      tokens_code: 94321,
      tokens_tests: 79569,
      tokens_docs: 76087,
      rate_code: "1.0000",
      rate_docs: "1.0000",
      amount_code_eur: "173.89",
      amount_docs_eur: "76.09",
      amount_eur: "249.98",
      replaces_id: "s-1",
      replaced_at: null,
      lines: null,
      kilotokens: "250.0",
    };
    const replaced = {
      ...valid,
      id: "s-1",
      created_at: "2026-10-10T13:36:08Z",
      rate_code: "2.0000",
      amount_code_eur: "347.78",
      amount_eur: "423.87",
      replaces_id: null,
      replaced_at: "2026-10-10T13:47:36Z",
      lines: null,
    };

    it("⚠️ a new statement is issued only after confirming it replaces the valid one", async () => {
      vi.mocked(getDeliveryStatement).mockResolvedValue(view({}, [valid, replaced]));
      vi.mocked(issueDeliveryStatement).mockResolvedValue(valid);
      const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
      render(<DeliveryStatementPanel versionId="v-170" />);

      const button = await screen.findByRole("button", { name: "Vydať nový súpis" });
      await userEvent.click(button);
      expect(confirm).toHaveBeenCalledWith(expect.stringMatching(/^Nahradiť súpis z .* za 249,98 €\?/));
      expect(issueDeliveryStatement).not.toHaveBeenCalled();

      await userEvent.click(button);
      await waitFor(() => expect(issueDeliveryStatement).toHaveBeenCalledWith("v-170", "s-2"));
      confirm.mockRestore();
    });

    it("the valid statement is marked, a replaced one is greyed out with the replacement date", async () => {
      vi.mocked(getDeliveryStatement).mockResolvedValue(view({}, [valid, replaced]));
      render(<DeliveryStatementPanel versionId="v-170" />);

      const items = await screen.findAllByTestId("issued-statement");
      expect(items).toHaveLength(2);
      const [first, second] = items as [HTMLElement, HTMLElement];
      expect(first).toHaveTextContent(/^platný.*249,98 €/);
      expect(second).toHaveTextContent(/^nahradený .* · .*423,87 €/);
      expect(second).not.toHaveTextContent("platný");
      expect(second.className).toContain("color-text-muted");
    });
  });
});
