// DEV-716, DEV-717 — the board of Projekty: its columns, the filters that work on both views, the sorting of the list
// and the words of time. Pure — the page and its components only draw what these say.
import { waitsOnPerson } from "@/lib/buildLight";
import type { BoardCard, BoardColumn } from "@/services/api/projectBoard";

export const COLUMNS: { id: BoardColumn; label: string; hint: string; foldable: boolean }[] = [
  { id: "new", label: "Nové", hint: "založené, ešte nič nenasadené", foldable: true },
  { id: "development", label: "Vo vývoji", hint: "verzia v stavbe", foldable: false },
  { id: "testing", label: "Na testovaní", hint: "v UAT čaká na zákazníka alebo na PROD", foldable: false },
  { id: "production", label: "V prevádzke", hint: "PROD beží, nič rozrobené", foldable: false },
  { id: "archived", label: "Archív", hint: "nevyvíja sa, inštalácie bežia ďalej", foldable: true },
];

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
export function waitsOnMe(card: BoardCard): boolean {
  return (card.open_versions ?? []).some(waitsOnPerson);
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

/** „pred chvíľou“, „pred 5 min“, „pred 3 h“, „pred 2 dňami“, „1. 12.“ — how long ago, in words. */
export function sinceWords(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return "";
  const seconds = Math.max(0, (now - Date.parse(iso)) / 1000);
  if (seconds < 60) return "pred chvíľou";
  if (seconds < 3600) return `pred ${Math.floor(seconds / 60)} min`;
  if (seconds < 86400) return `pred ${Math.floor(seconds / 3600)} h`;
  const days = Math.floor(seconds / 86400);
  if (days === 1) return "včera";
  if (days < 14) return `pred ${days} dňami`;
  const d = new Date(iso);
  return `${d.getDate()}. ${d.getMonth() + 1}. ${d.getFullYear() === new Date(now).getFullYear() ? "" : d.getFullYear()}`.trim();
}
