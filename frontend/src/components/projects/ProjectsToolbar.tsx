// DEV-717 — above the board and the list: Tabuľa / Zoznam, the search, the filters and „Len čakajúce na mňa (N)“;
// they work on both views and are remembered.
import { KIND_LABELS, NO_FILTERS, type Filters } from "@/lib/projectBoard";

interface Props {
  mode: "board" | "list";
  onMode: (mode: "board" | "list") => void;
  filters: Filters;
  onFilters: (filters: Filters) => void;
  choices: { owners: string[]; customers: string[]; kinds: string[] };
  waiting: number;
}

const SELECT_CLS =
  "rounded-lg border border-[var(--color-border-strong)] bg-[var(--color-canvas)] px-2 py-1 text-xs text-[var(--color-text-primary)]";

export default function ProjectsToolbar({ mode, onMode, filters, onFilters, choices, waiting }: Props) {
  const set = (change: Partial<Filters>) => onFilters({ ...filters, ...change });
  const any = JSON.stringify(filters) !== JSON.stringify(NO_FILTERS);
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2">
      <div role="radiogroup" aria-label="Zobrazenie" className="flex overflow-hidden rounded-lg border border-[var(--color-border-strong)]">
        {(["board", "list"] as const).map((m) => (
          <button
            key={m}
            type="button"
            role="radio"
            aria-checked={mode === m}
            onClick={() => onMode(m)}
            className={`px-3 py-1 text-xs ${
              mode === m ? "bg-[var(--color-surface-active)] font-semibold text-[var(--color-text-primary)]" : "text-[var(--color-text-secondary)]"
            }`}
          >
            {m === "board" ? "Tabuľa" : "Zoznam"}
          </button>
        ))}
      </div>
      <input
        type="search"
        spellCheck={false}
        value={filters.search}
        onChange={(e) => set({ search: e.target.value })}
        placeholder="Hľadať projekt"
        aria-label="Hľadať projekt"
        className="w-full rounded-lg border border-[var(--color-border-strong)] bg-[var(--color-canvas)] px-3 py-1 text-xs text-[var(--color-text-primary)] placeholder-[var(--color-text-muted)] sm:w-52"
      />
      <label className="flex items-center gap-1 text-xs text-[var(--color-text-secondary)]">
        Vlastník:
        <select aria-label="Vlastník" value={filters.owner} onChange={(e) => set({ owner: e.target.value })} className={SELECT_CLS}>
          <option value="">Všetci</option>
          {choices.owners.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
      </label>
      <label className="flex items-center gap-1 text-xs text-[var(--color-text-secondary)]">
        Zákazník:
        <select aria-label="Zákazník" value={filters.customer} onChange={(e) => set({ customer: e.target.value })} className={SELECT_CLS}>
          <option value="">Všetci</option>
          {choices.customers.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
      </label>
      <label className="flex items-center gap-1 text-xs text-[var(--color-text-secondary)]">
        Druh:
        <select aria-label="Druh" value={filters.kind} onChange={(e) => set({ kind: e.target.value })} className={SELECT_CLS}>
          <option value="">Všetky</option>
          {choices.kinds.map((k) => (
            <option key={k} value={k}>
              {KIND_LABELS[k] ?? k}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        aria-pressed={filters.waitingOnly}
        onClick={() => set({ waitingOnly: !filters.waitingOnly })}
        className={`rounded-lg border px-2.5 py-1 text-xs ${
          filters.waitingOnly
            ? "border-[var(--color-state-warning-fg)] bg-[var(--color-state-warning-bg)] font-semibold text-[var(--color-state-warning-fg)]"
            : "border-[var(--color-border-strong)] text-[var(--color-text-secondary)]"
        }`}
      >
        Len čakajúce na mňa ({waiting})
      </button>
      {any && (
        <button type="button" onClick={() => onFilters(NO_FILTERS)} className="text-xs text-[var(--color-text-link)] hover:underline">
          Zrušiť filtre
        </button>
      )}
    </div>
  );
}
