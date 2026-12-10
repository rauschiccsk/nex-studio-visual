// DEV-716 — a project's card on the board of Projekty, like a ticket's card in Plane: the project's colour and
// abbreviation, its owner, the work in progress and whether it waits on the person, the installations at the customers
// with whether they live, a red CI or an older template only when they are, the open tickets and the last change.
// 10.12.2026 the Director: „Karty projektu chcem mať farebné prehľadné a aby dôležité informácie bolo vidno na karte…“
import type { DragEvent, MouseEvent } from "react";
import ProjectBadge from "@/components/project/ProjectBadge";
import { PHASE_LABELS, type BuildPhase } from "@/components/cockpit/labels";
import { lightOf, waitsOnPerson } from "@/lib/buildLight";
import { brandOf } from "@/lib/projectBrand";
import { sinceWords } from "@/lib/projectBoard";
import { statusKey, type Asked } from "@/hooks/useInstallationStatuses";
import type { BoardCard, BoardInstallation } from "@/services/api/projectBoard";

export interface CardActions {
  onOpen: () => void;
  onControlCenter?: () => void;
  onNewVersion?: () => void;
  onUat?: () => void;
  onPin: () => void;
  pinned: boolean;
  /** Archive or bring back — asked once more by the page. */
  onArchive: () => void;
}

interface Props extends CardActions {
  card: BoardCard;
  statuses: Record<string, Asked>;
  draggable?: boolean;
}

function HealthDot({ asked }: { asked: Asked | undefined }) {
  if (asked === undefined || asked === "asking") {
    return <span className="h-1.5 w-1.5 rounded-full bg-[var(--color-border-strong)]" title="pýtam sa inštalácie…" />;
  }
  if (asked === "unknown") {
    return <span className="h-1.5 w-1.5 rounded-full bg-[var(--color-text-muted)]" title="nevedno, či žije" />;
  }
  const up = asked.state === "up" || asked.state === "answers";
  return (
    <span
      data-health={up ? "up" : "down"}
      className={`h-1.5 w-1.5 rounded-full ${up ? "bg-[var(--color-status-success)]" : "bg-[var(--color-status-error)]"}`}
      title={up ? "odpovedá" : `neodpovedá${asked.detail ? ` — ${asked.detail}` : ""}`}
    />
  );
}

function InstallationChip({ installation, asked }: { installation: BoardInstallation; asked: Asked | undefined }) {
  const env = installation.environment === "uat" ? "UAT" : "PROD";
  const extra =
    installation.environment === "uat" && installation.awaits_prod
      ? " · akceptované — čaká na PROD"
      : installation.environment === "uat" && installation.tested != null && installation.total
        ? ` · ${installation.tested}/${installation.total}`
        : "";
  return (
    <span
      className={`inline-flex max-w-full items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] ${
        installation.environment === "prod"
          ? "border-[var(--color-border-strong)] text-[var(--color-text-secondary)]"
          : "border-dashed border-[var(--color-border-strong)] text-[var(--color-text-secondary)]"
      }`}
    >
      <HealthDot asked={asked} />
      <span className="truncate">
        {env} {installation.customer_name} <span className="font-mono text-[var(--color-role-version,currentColor)]">{installation.version}</span>
        {extra}
      </span>
    </span>
  );
}

const ACTION_CLS =
  "rounded px-1.5 py-0.5 text-[10px] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text-primary)]";

export default function ProjectCard({ card, statuses, draggable, ...actions }: Props) {
  const brand = brandOf(card);
  const build = card.open_versions?.[0];
  const waiting = (card.open_versions ?? []).filter(waitsOnPerson);
  const more = (card.open_versions?.length ?? 0) - 1;
  const stop = (fn?: () => void) => (e: MouseEvent) => {
    e.stopPropagation();
    fn?.();
  };
  const onDragStart = (e: DragEvent) => {
    e.dataTransfer.setData("text/x-nsv-project", card.slug);
    e.dataTransfer.effectAllowed = "move";
  };
  return (
    <article
      aria-label={card.name}
      data-project-card={card.slug}
      draggable={draggable}
      onDragStart={draggable ? onDragStart : undefined}
      onClick={actions.onOpen}
      onKeyDown={(e) => {
        if (e.key === "Enter") actions.onOpen();
      }}
      tabIndex={0}
      className="group relative cursor-pointer overflow-hidden rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)] p-3 pl-4 text-left shadow-sm transition-colors hover:border-[var(--color-border-strong)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-accent-primary)]"
    >
      <span className={`absolute inset-y-0 left-0 w-1 ${brand.stripe}`} aria-hidden="true" />

      <div className="flex items-start gap-2">
        <ProjectBadge slug={card.slug} name={card.name} brand={card} size="sm" />
        <span className="min-w-0 flex-1 truncate text-sm font-semibold text-[var(--color-role-name,var(--color-text-primary))]">
          {card.name}
        </span>
        <span
          className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[var(--color-surface-active)] text-[9px] font-semibold text-[var(--color-text-secondary)]"
          title={card.owner_name ? `Vlastník: ${card.owner_name}` : "Vlastník"}
        >
          {card.owner_initials}
        </span>
      </div>

      {build && (
        <p className="mt-1.5 flex items-center gap-1.5 text-xs text-[var(--color-text-secondary)]">
          <span className={`h-2 w-2 shrink-0 rounded-full ${lightOf(build).dot}`} aria-hidden="true" />
          <span className="truncate">
            <span className="font-mono text-[var(--color-role-version,currentColor)]">{build.version_number}</span> ·{" "}
            {PHASE_LABELS[build.stage as BuildPhase] ?? build.stage}
            {build.tasks_total ? ` · ${build.tasks_done}/${build.tasks_total} úloh` : ""} · {lightOf(build).label}
            {more > 0 ? ` · +${more} ďalšie` : ""}
          </span>
        </p>
      )}

      {waiting.length > 0 && (
        <p className="mt-1.5 inline-flex items-center gap-1 rounded bg-[var(--color-state-warning-bg)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--color-state-warning-fg)]">
          čaká na teba
          {waiting[0]!.waiting_since ? ` · ${sinceWords(waiting[0]!.waiting_since).replace(/^pred /, "")}` : ""}
        </p>
      )}

      {(card.installations?.length ?? 0) > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {card.installations!.map((i) => (
            <InstallationChip
              key={`${i.customer_id}:${i.environment}`}
              installation={i}
              asked={statuses[statusKey(i.customer_id, i.environment)]}
            />
          ))}
        </div>
      )}

      {((card.ci_red?.length ?? 0) > 0 || card.kit_latest) && (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {(card.ci_red?.length ?? 0) > 0 && (
            <span className="rounded bg-[var(--color-state-error-bg)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--color-state-error-fg)]">
              CI červené
            </span>
          )}
          {card.kit_latest && (
            <span className="rounded bg-[var(--color-state-warning-bg)] px-1.5 py-0.5 text-[10px] text-[var(--color-state-warning-fg)]">
              šablóna {card.kit_version} → {card.kit_latest}
            </span>
          )}
        </div>
      )}

      <div className="mt-2 flex items-center justify-between gap-2 text-[10px] text-[var(--color-text-muted)]">
        <span>
          {card.tickets && card.tickets.todo + card.tickets.in_review + card.tickets.other > 0
            ? `tikety: ${card.tickets.todo} Todo · ${card.tickets.in_review} In Review`
            : ""}
        </span>
        <span>{sinceWords(card.last_change)}</span>
      </div>

      <div className="absolute right-1.5 top-8 hidden flex-col items-end gap-0.5 rounded-md border border-[var(--color-border-default)] bg-[var(--color-surface)] p-1 shadow-md group-hover:flex group-focus-within:flex">
        {actions.onControlCenter && (
          <button type="button" className={ACTION_CLS} onClick={stop(actions.onControlCenter)}>
            Riadiace centrum
          </button>
        )}
        {actions.onNewVersion && (
          <button type="button" className={ACTION_CLS} onClick={stop(actions.onNewVersion)}>
            Nová verzia
          </button>
        )}
        {actions.onUat && (
          <button type="button" className={ACTION_CLS} onClick={stop(actions.onUat)}>
            UAT
          </button>
        )}
        <button type="button" className={ACTION_CLS} onClick={stop(actions.onPin)}>
          {actions.pinned ? "Odopnúť" : "Pripnúť"}
        </button>
        <button type="button" className={ACTION_CLS} onClick={stop(actions.onArchive)}>
          {card.column === "archived" ? "Vrátiť z archívu" : "Archivovať"}
        </button>
      </div>
    </article>
  );
}
