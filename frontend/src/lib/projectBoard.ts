// DEV-716, DEV-717 — the board of Projekty: its columns, the filters that work on both views, the sorting of the list
// and the words of time. Pure — the page and its components only draw what these say.
import { waitsOnPerson } from "@/lib/buildLight";
import type { BoardCard, BoardColumn, BoardInstallation } from "@/services/api/projectBoard";

/**
 * The columns of the board and the colour of a card's stripe in each (DEV-722 — 10.12.2026 the Director: „Dajme
 * k tomu nejaký význam, farby bez nejakého významu sa mi nepáči. Dajme tie pruhy podľa toho v ktorom stlpci sú karty:
 * Archív (sivaá), Nové (ostro-biela), vo vývoji (modrá), na testovaní (žltá) na prevádzke (zelená).“). „Ostro biela“
 * is the strongest text colour: white in the dark mode, and dark in the light one, where white on a white card is not
 * seen.
 */
export const COLUMNS: { id: BoardColumn; label: string; hint: string; foldable: boolean; stripe: string }[] = [
  {
    id: "new",
    label: "Nové",
    hint: "založené, ešte nič nenasadené",
    foldable: true,
    stripe: "bg-[var(--color-text-primary)]",
  },
  {
    id: "development",
    label: "Vo vývoji",
    hint: "verzia v stavbe",
    foldable: false,
    stripe: "bg-[var(--color-accent-primary)]",
  },
  {
    id: "testing",
    label: "Na testovaní",
    hint: "v UAT čaká na zákazníka alebo na PROD",
    foldable: false,
    stripe: "bg-[var(--color-status-warning)]",
  },
  {
    id: "production",
    label: "V prevádzke",
    hint: "PROD beží, nič rozrobené",
    foldable: false,
    stripe: "bg-[var(--color-status-success)]",
  },
  {
    id: "archived",
    label: "Archív",
    hint: "nevyvíja sa, inštalácie bežia ďalej",
    foldable: true,
    stripe: "bg-[var(--color-text-muted)]",
  },
];

/** DEV-721 — a customer's installations on one line: UAT and PROD side by side, in the order the board gave them. */
export function byCustomer(card: BoardCard): { customerId: string; name: string; uat?: BoardInstallation; prod?: BoardInstallation }[] {
  const rows = new Map<string, { customerId: string; name: string; uat?: BoardInstallation; prod?: BoardInstallation }>();
  for (const i of card.installations ?? []) {
    const row = rows.get(i.customer_id) ?? { customerId: i.customer_id, name: i.customer_name };
    row[i.environment] = i;
    rows.set(i.customer_id, row);
  }
  return [...rows.values()];
}

export const KIND_LABELS: Record<string, string> = { standard: "Štandardný", web: "Web projekt" };

export interface Filters {
  search: string;
  owner: string;
  customer: string;
  kind: string;
  waitingOnly: boolean;
}

export const NO_FILTERS: Filters = { search: "", owner: "", customer: "", kind: "", waitingOnly: false };

/** Accents and case do not matter — „mager“ finds MÁGERSTAV, „nib“ finds NIB. */
function plain(text: string): string {
  return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}

/** The card waits on the person: one of its builds stops on the Manažér. */
/** The builds of the card that wait on the person — none in the archive: an archived project is not developed, so it
 * waits on nobody (DEV-725 — 11.12.2026 NEX ProductCatalogs, archived, showed „čaká na teba · 5. 9.“ and counted in
 * „Len čakajúce na mňa“). Its build line stays on the card: that is what comes back with it. */
export function waitingOnMe(card: BoardCard): NonNullable<BoardCard["open_versions"]> {
  return card.column === "archived" ? [] : (card.open_versions ?? []).filter(waitsOnPerson);
}

export function waitsOnMe(card: BoardCard): boolean {
  return waitingOnMe(card).length > 0;
}

function customersOf(card: BoardCard): string[] {
  return [...new Set((card.installations ?? []).map((i) => i.customer_name))];
}

export function matches(card: BoardCard, filters: Filters): boolean {
  const words = plain(filters.search.trim());
  if (words && !plain(`${card.name} ${card.abbreviation ?? ""} ${card.slug}`).includes(words)) return false;
  if (filters.owner && (card.owner_name ?? "") !== filters.owner) return false;
  if (filters.customer && !customersOf(card).includes(filters.customer)) return false;
  if (filters.kind && card.type !== filters.kind) return false;
  if (filters.waitingOnly && !waitsOnMe(card)) return false;
  return true;
}

/** The choices of a filter — from the cards themselves, never a list kept beside them. */
export function choices(cards: BoardCard[]): { owners: string[]; customers: string[]; kinds: string[] } {
  const sorted = (values: string[]) => [...new Set(values)].filter(Boolean).sort((a, b) => a.localeCompare(b, "sk"));
  return {
    owners: sorted(cards.map((c) => c.owner_name ?? "")),
    customers: sorted(cards.flatMap(customersOf)),
    kinds: sorted(cards.map((c) => c.type)),
  };
}

export type SortKey = "name" | "column" | "version" | "owner" | "last_change";

const COLUMN_ORDER = Object.fromEntries(COLUMNS.map((c, i) => [c.id, i]));

/** The version a card is about: the build in progress, else the newest PROD, else the newest UAT. */
export function currentVersion(card: BoardCard): string {
  const build = card.open_versions?.[0]?.version_number;
  const prod = (card.installations ?? []).find((i) => i.environment === "prod")?.version;
  const uat = (card.installations ?? []).find((i) => i.environment === "uat")?.version;
  return build ?? prod ?? uat ?? "";
}

function versionParts(v: string): number[] {
  return v.split(".").map((p) => Number.parseInt(p, 10) || 0);
}

export function sortCards(cards: BoardCard[], key: SortKey, ascending: boolean): BoardCard[] {
  const by: Record<SortKey, (a: BoardCard, b: BoardCard) => number> = {
    name: (a, b) => a.name.localeCompare(b.name, "sk"),
    column: (a, b) => COLUMN_ORDER[a.column]! - COLUMN_ORDER[b.column]!,
    version: (a, b) => {
      const [x, y] = [versionParts(currentVersion(a)), versionParts(currentVersion(b))];
      for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) - (y[i] ?? 0);
      return 0;
    },
    owner: (a, b) => (a.owner_name ?? "").localeCompare(b.owner_name ?? "", "sk"),
    last_change: (a, b) => Date.parse(a.last_change) - Date.parse(b.last_change),
  };
  const sorted = [...cards].sort(by[key]);
  return ascending ? sorted : sorted.reverse();
}
