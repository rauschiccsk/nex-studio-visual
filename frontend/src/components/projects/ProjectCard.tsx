// DEV-716 — a project's card on the board of Projekty, like a ticket's card in Plane: the project's abbreviation, its
// owner, the work in progress and whether it waits on the person, the installations at the customers with whether they
// live, a red CI or an older template only when they are, the open tickets and the last change.
// 10.12.2026 the Director: „Karty projektu chcem mať farebné prehľadné a aby dôležité informácie bolo vidno na karte…“
// DEV-721 — a customer's UAT and PROD on one line. DEV-722 — „…zväčšiť karty a aj písmená … Netreba každé pole
// orámovať“: nothing on the card smaller than 13 points, no frames but where something waits on the person or is red,
// the stripe in the colour of the card's column, and the pin always in sight.
import type { DragEvent, MouseEvent } from "react";
import { Pin, PinOff } from "lucide-react";
import ProjectBadge from "@/components/project/ProjectBadge";
import ProjectSigns from "@/components/project/ProjectSigns";
import { PHASE_LABELS, type BuildPhase } from "@/components/cockpit/labels";
import { lightOf, type Light } from "@/lib/buildLight";
import { byCustomer, COLUMNS, waitingOnMe } from "@/lib/projectBoard";
import { sinceWords } from "@/utils/elapsed";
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
    return <span className="h-2 w-2 shrink-0 rounded-full bg-[var(--color-border-strong)]" title="pýtam sa inštalácie…" />;
  }
  if (asked === "unknown") {
    return <span className="h-2 w-2 shrink-0 rounded-full bg-[var(--color-text-muted)]" title="nevedno, či žije" />;
  }
  const up = asked.state === "up" || asked.state === "answers";
  return (
    <span
      data-health={up ? "up" : "down"}
      className={`h-2 w-2 shrink-0 rounded-full ${up ? "bg-[var(--color-status-success)]" : "bg-[var(--color-status-error)]"}`}
      title={up ? "odpovedá" : `neodpovedá${asked.detail ? ` — ${asked.detail}` : ""}`}
    />
  );
}

function Environment({ installation, asked }: { installation: BoardInstallation; asked: Asked | undefined }) {
  const uat = installation.environment === "uat";
  const extra =
    uat && installation.awaits_prod
      ? " · akceptované — čaká na PROD"
      : uat && installation.tested != null && installation.total
        ? ` · ${installation.tested}/${installation.total}`
        : "";
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap">
      <HealthDot asked={asked} />
      {uat ? "UAT" : "PROD"}{" "}
      <span className="font-mono text-[var(--color-role-version,currentColor)]">{installation.version}</span>
      {extra}
    </span>
  );
}

const ARCHIVED_LIGHT: Light = { turn: "archived", label: "stojí v archíve" };

const ACTION_CLS =
  "rounded px-2 py-1 text-[13px] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text-primary)]";

export default function ProjectCard({ card, statuses, draggable, ...actions }: Props) {
  const column = COLUMNS.find((c) => c.id === card.column);
  const build = card.open_versions?.[0];
  const waiting = waitingOnMe(card);
  // DEV-725 — an archived project's build waits on nobody: its line says it stands in the archive, not „čaká na teba“.
  const light = build && card.column === "archived" ? ARCHIVED_LIGHT : build ? lightOf(build) : null;
  const more = (card.open_versions?.length ?? 0) - 1;
  const stop = (fn?: () => void) => (e: MouseEvent) => {
    e.stopPropagation();
    fn?.();
  };
  const onDragStart = (e: DragEvent) => {
    e.dataTransfer.setData("text/x-nsv-project", card.slug);
    e.dataTransfer.effectAllowed = "move";
  };
  const pinLabel = actions.pinned ? "Odopnúť projekt" : "Pripnúť projekt";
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
      className="group relative cursor-pointer overflow-hidden rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)] p-4 pl-5 text-left text-[13px] shadow-sm transition-colors hover:border-[var(--color-border-strong)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-accent-primary)]"
    >
      <span
        data-stripe={card.column}
        className={`absolute inset-y-0 left-0 w-1.5 ${column?.stripe ?? ""}`}
        title={column?.label}
        aria-hidden="true"
      />

      <div className="flex items-center gap-2">
        <ProjectBadge slug={card.slug} name={card.name} brand={card} size="base" />
        <span className="min-w-0 flex-1 truncate text-base font-semibold text-[var(--color-role-name,var(--color-text-primary))]">
          {card.name}
        </span>
        <button
          type="button"
          onClick={stop(actions.onPin)}
          aria-label={pinLabel}
          aria-pressed={actions.pinned}
          title={pinLabel}
          className={`shrink-0 rounded p-1 hover:bg-[var(--color-surface-hover)] ${
            actions.pinned
              ? "text-[var(--color-accent-text)]"
              : "text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)]"
          }`}
        >
          {actions.pinned ? <Pin className="h-4 w-4 fill-current" /> : <PinOff className="h-4 w-4" />}
        </button>
        <span
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--color-surface-active)] text-[13px] font-semibold text-[var(--color-text-secondary)]"
          title={card.owner_name ? `Vlastník: ${card.owner_name}` : "Vlastník"}
        >
          {card.owner_initials}
        </span>
      </div>

      {build && (
        <p className="mt-2 flex items-center gap-1.5 text-[var(--color-text-secondary)]">
          {/* DEV-1038 — the same signs as the strip „Rozpracované“: the step's icon and whose turn it is. */}
          <ProjectSigns step={build.stage} turn={light!.turn} turnLabel={light!.label} />
          <span className="truncate">
            <span className="font-mono text-[var(--color-role-version,currentColor)]">{build.version_number}</span> ·{" "}
            {PHASE_LABELS[build.stage as BuildPhase] ?? build.stage}
            {build.tasks_total ? ` · ${build.tasks_done}/${build.tasks_total} úloh` : ""} · {light!.label}
            {more > 0 ? ` · +${more} ďalšie` : ""}
          </span>
        </p>
      )}

      {waiting.length > 0 && (
        <p className="mt-2 inline-flex items-center gap-1 rounded bg-[var(--color-state-warning-bg)] px-2 py-0.5 font-medium text-[var(--color-state-warning-fg)]">
          čaká na teba
          {waiting[0]!.waiting_since ? ` · ${sinceWords(waiting[0]!.waiting_since).replace(/^pred /, "")}` : ""}
        </p>
      )}

      {(card.installations?.length ?? 0) > 0 && (
        <ul className="mt-2 space-y-1 text-[var(--color-text-secondary)]">
          {byCustomer(card).map((row) => (
            <li key={row.customerId} data-installation-row={row.customerId} className="flex flex-wrap items-center gap-x-2">
              <span className="min-w-0 truncate text-[var(--color-text-primary)]">{row.name}</span>
              {row.uat && <Environment installation={row.uat} asked={statuses[statusKey(row.customerId, "uat")]} />}
              {row.prod && <Environment installation={row.prod} asked={statuses[statusKey(row.customerId, "prod")]} />}
            </li>
          ))}
        </ul>
      )}

      {((card.ci_red?.length ?? 0) > 0 || card.kit_latest) && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {(card.ci_red?.length ?? 0) > 0 && (
            <span className="rounded bg-[var(--color-state-error-bg)] px-2 py-0.5 font-medium text-[var(--color-state-error-fg)]">
              CI červené
            </span>
          )}
          {card.kit_latest && (
            <span className="rounded bg-[var(--color-state-warning-bg)] px-2 py-0.5 text-[var(--color-state-warning-fg)]">
              šablóna {card.kit_version} → {card.kit_latest}
            </span>
          )}
        </div>
      )}

      <div className="mt-2 flex items-center justify-between gap-2 text-[var(--color-text-muted)]">
        <span>
          {card.tickets && card.tickets.todo + card.tickets.in_review + card.tickets.other > 0
            ? `tikety: ${card.tickets.todo} Todo · ${card.tickets.in_review} In Review`
            : ""}
        </span>
        <span>{sinceWords(card.last_change)}</span>
      </div>

      <div
        data-card-menu
        className="absolute right-2 top-12 hidden flex-col items-end gap-0.5 rounded-md border border-[var(--color-border-default)] bg-[var(--color-surface)] p-1 shadow-md group-hover:flex group-focus-within:flex"
      >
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
        <button type="button" className={ACTION_CLS} onClick={stop(actions.onArchive)}>
          {card.column === "archived" ? "Vrátiť z archívu" : "Archivovať"}
        </button>
      </div>
    </article>
  );
}
