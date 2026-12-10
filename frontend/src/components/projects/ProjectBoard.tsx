// DEV-716 — the board of Projekty: a column for each real state, its count in the header, the edge columns foldable;
// a project goes into the archive or out of it by dragging its card (asked once more by the page), nowhere else.
import { useState, type DragEvent } from "react";
import ProjectCard, { type CardActions } from "@/components/projects/ProjectCard";
import { COLUMNS } from "@/lib/projectBoard";
import type { Asked } from "@/hooks/useInstallationStatuses";
import type { BoardCard, BoardColumn } from "@/services/api/projectBoard";

interface Props {
  cards: BoardCard[];
  statuses: Record<string, Asked>;
  folded: BoardColumn[];
  onFold: (column: BoardColumn) => void;
  actionsOf: (card: BoardCard) => CardActions;
  /** A card dropped into the archive, or out of it into another column. */
  onMoveToArchive: (card: BoardCard, archive: boolean) => void;
}

export default function ProjectBoard({ cards, statuses, folded, onFold, actionsOf, onMoveToArchive }: Props) {
  const [over, setOver] = useState<BoardColumn | null>(null);
  const drop = (column: BoardColumn) => (e: DragEvent) => {
    e.preventDefault();
    setOver(null);
    const card = cards.find((c) => c.slug === e.dataTransfer.getData("text/x-nsv-project"));
    if (!card) return;
    if (column === "archived" && card.column !== "archived") onMoveToArchive(card, true);
    else if (column !== "archived" && card.column === "archived") onMoveToArchive(card, false);
  };
  return (
    // On a narrow screen the columns scroll sideways on purpose (DEV-716); the frame itself fits.
    <div className="flex gap-3 overflow-x-auto pb-2" role="list" aria-label="Tabuľa projektov" data-scroll-x>
      {COLUMNS.map((column) => {
        const inColumn = cards.filter((c) => c.column === column.id);
        const isFolded = column.foldable && folded.includes(column.id);
        return (
          <section
            key={column.id}
            role="listitem"
            aria-label={column.label}
            onDragOver={(e) => {
              e.preventDefault();
              setOver(column.id);
            }}
            onDragLeave={() => setOver(null)}
            onDrop={drop(column.id)}
            className={`flex shrink-0 flex-col rounded-lg border bg-[var(--color-surface)] ${
              isFolded ? "w-11" : "w-[21rem]"
            } ${over === column.id ? "border-[var(--color-accent-primary)]" : "border-[var(--color-border-default)]"}`}
          >
            <header className={`flex items-center gap-1.5 px-2.5 py-2 ${isFolded ? "flex-col" : ""}`}>
              <h2
                className={`text-sm font-semibold text-[var(--color-role-heading,var(--color-text-primary))] ${
                  isFolded ? "[writing-mode:vertical-rl]" : ""
                }`}
                title={column.hint}
              >
                {column.label}
              </h2>
              <span className="rounded-full bg-[var(--color-surface-active)] px-2 text-[13px] text-[var(--color-text-secondary)]">
                {inColumn.length}
              </span>
              {column.foldable && (
                <button
                  type="button"
                  aria-expanded={!isFolded}
                  aria-label={isFolded ? `Rozbaliť ${column.label}` : `Zbaliť ${column.label}`}
                  onClick={() => onFold(column.id)}
                  className={`text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)] ${isFolded ? "" : "ml-auto"}`}
                >
                  {isFolded ? "▸" : "▾"}
                </button>
              )}
            </header>
            {!isFolded && (
              <div className="flex flex-col gap-2 px-2 pb-2">
                {inColumn.length === 0 && (
                  <p className="px-1 py-2 text-[13px] text-[var(--color-text-muted)]">{column.hint}</p>
                )}
                {inColumn.map((card) => (
                  <ProjectCard key={card.slug} card={card} statuses={statuses} draggable {...actionsOf(card)} />
                ))}
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}
