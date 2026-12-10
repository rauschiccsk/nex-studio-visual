// DEV-717 — Projekty as a dense table: the project, its column, the version, UAT, PROD, CI, the owner and the last
// change; every column sorts. DEV-722 — the pin on every row, always in sight, and nothing smaller than 13 points.
import { Pin, PinOff } from "lucide-react";
import ProjectBadge from "@/components/project/ProjectBadge";
import { COLUMNS, currentVersion, sortCards, type SortKey } from "@/lib/projectBoard";
import { sinceWords } from "@/utils/elapsed";
import { waitsOnPerson } from "@/lib/buildLight";
import type { BoardCard } from "@/services/api/projectBoard";

interface Props {
  cards: BoardCard[];
  sort: { key: SortKey; ascending: boolean };
  onSort: (sort: { key: SortKey; ascending: boolean }) => void;
  onOpen: (card: BoardCard) => void;
  pinnedSlug: string | null;
  onPin: (card: BoardCard) => void;
}

const COLUMN_LABEL = Object.fromEntries(COLUMNS.map((c) => [c.id, c.label]));
const HEADERS: { key: SortKey | null; label: string }[] = [
  { key: null, label: "" },
  { key: "name", label: "Projekt" },
  { key: "column", label: "Stav" },
  { key: "version", label: "Verzia" },
  { key: null, label: "UAT" },
  { key: null, label: "PROD" },
  { key: null, label: "CI" },
  { key: "owner", label: "Vlastník" },
  { key: "last_change", label: "Posledná zmena" },
];

function envList(card: BoardCard, env: "uat" | "prod"): string {
  return (card.installations ?? [])
    .filter((i) => i.environment === env)
    .map((i) => `${i.customer_name} ${i.version}`)
    .join(", ");
}

export default function ProjectList({ cards, sort, onSort, onOpen, pinnedSlug, onPin }: Props) {
  const rows = sortCards(cards, sort.key, sort.ascending);
  return (
    <div className="overflow-x-auto rounded-lg border border-[var(--color-border-default)]">
      <table className="w-full text-left text-[13px]">
        <thead>
          <tr className="border-b border-[var(--color-border-default)] text-[var(--color-role-heading,var(--color-text-muted))]">
            {HEADERS.map((h) => (
              <th
                key={h.label || "pin"}
                className="whitespace-nowrap px-3 py-1.5 font-medium"
                aria-sort={h.key && sort.key === h.key ? (sort.ascending ? "ascending" : "descending") : undefined}
              >
                {h.key ? (
                  <button
                    type="button"
                    onClick={() => onSort({ key: h.key!, ascending: sort.key === h.key ? !sort.ascending : true })}
                    className="hover:text-[var(--color-text-primary)]"
                  >
                    {h.label}
                    {sort.key === h.key ? (sort.ascending ? " ▲" : " ▼") : ""}
                  </button>
                ) : (
                  h.label
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((card) => (
            <tr
              key={card.slug}
              onClick={() => onOpen(card)}
              className="cursor-pointer border-b border-[var(--color-border-default)] last:border-b-0 hover:bg-[var(--color-surface-hover)]"
            >
              <td className="w-8 px-2 py-1">
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onPin(card);
                  }}
                  aria-label={pinnedSlug === card.slug ? "Odopnúť projekt" : "Pripnúť projekt"}
                  aria-pressed={pinnedSlug === card.slug}
                  title={pinnedSlug === card.slug ? "Odopnúť projekt" : "Pripnúť projekt"}
                  className={`rounded p-1 hover:bg-[var(--color-surface-hover)] ${
                    pinnedSlug === card.slug
                      ? "text-[var(--color-accent-primary)]"
                      : "text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)]"
                  }`}
                >
                  {pinnedSlug === card.slug ? <Pin className="h-4 w-4 fill-current" /> : <PinOff className="h-4 w-4" />}
                </button>
              </td>
              <td className="whitespace-nowrap px-3 py-1">
                <ProjectBadge slug={card.slug} name={card.name} brand={card} size="base" className="mr-1.5 align-middle" />
                <span className="font-medium text-[var(--color-role-name,var(--color-text-primary))]">{card.name}</span>
              </td>
              <td className="whitespace-nowrap px-3 py-1 text-[var(--color-text-secondary)]">
                {COLUMN_LABEL[card.column]}
                {(card.open_versions ?? []).some(waitsOnPerson) && (
                  <span className="ml-1.5 rounded bg-[var(--color-state-warning-bg)] px-1.5 text-[var(--color-state-warning-fg)]">
                    čaká na teba
                  </span>
                )}
              </td>
              <td className="whitespace-nowrap px-3 py-1 font-mono text-[var(--color-role-version,var(--color-text-primary))]">
                {currentVersion(card)}
              </td>
              <td className="px-3 py-1 text-[var(--color-text-secondary)]">{envList(card, "uat")}</td>
              <td className="px-3 py-1 text-[var(--color-text-secondary)]">{envList(card, "prod")}</td>
              <td className="whitespace-nowrap px-3 py-1">
                {(card.ci_red?.length ?? 0) > 0 ? (
                  <span className="text-[var(--color-state-error-fg)]">červené</span>
                ) : (
                  <span className="text-[var(--color-text-muted)]">—</span>
                )}
              </td>
              <td className="whitespace-nowrap px-3 py-1 text-[var(--color-text-secondary)]">{card.owner_name ?? "—"}</td>
              <td className="whitespace-nowrap px-3 py-1 text-[var(--color-text-muted)]">{sinceWords(card.last_change)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
