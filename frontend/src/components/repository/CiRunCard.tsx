import { useNavigate } from "react-router-dom";
import {
  Ban,
  CheckCircle2,
  CircleAlert,
  Clock,
  ExternalLink,
  FlaskConical,
  GitBranch,
  HelpCircle,
  Loader2,
  Rocket,
} from "lucide-react";

import { fmtDeployTime } from "@/components/deploy/version";
import { duration } from "@/lib/ciRuns";
import type { CiRun } from "@/services/api/ciRuns";
import { useActiveContextStore } from "@/store/activeContextStore";

/**
 * DEV-84 — one CI run as GitHub's Actions page shows it: its state, check and number, branch, commit, who, when and how
 * long (counting while it runs), the step that failed, and what only the cockpit knows — the task its commit belongs to
 * (a link into the task plan) and the customers whose UAT or PROD runs the commit.
 *
 * DEV-1101 — one card for the repository tab and for Riadiace centrum while a version waits for its checks, so the two
 * never show a run differently. 30.12.2026 the Director: „dlho čakáme vždy na CI, chcel by som aby počas čakania by
 * bolo zobrazené stav CI, už to máme urobené v záložke Repozitár“.
 */

interface Look {
  icon: typeof CheckCircle2;
  tone: string;
  spin?: boolean;
}

const UNKNOWN_LOOK: Look = { icon: HelpCircle, tone: "text-[var(--color-text-muted)]" };

const STATE_LOOK: Record<string, Look> = {
  success: { icon: CheckCircle2, tone: "text-[var(--color-state-success-fg)]" },
  failure: { icon: CircleAlert, tone: "text-[var(--color-state-error-fg)]" },
  running: { icon: Loader2, tone: "text-[var(--color-state-warning-fg)]", spin: true },
  waiting: { icon: Clock, tone: "text-[var(--color-state-warning-fg)]" },
  cancelled: { icon: Ban, tone: "text-[var(--color-text-muted)]" },
  other: UNKNOWN_LOOK,
  proof: { icon: FlaskConical, tone: "text-[var(--color-text-secondary)]" },
  proof_passed: { icon: CircleAlert, tone: "text-[var(--color-state-warning-fg)]" },
  proof_elsewhere: { icon: FlaskConical, tone: "text-[var(--color-text-muted)]" },
};

export default function CiRunCard({ run }: { run: CiRun }) {
  const navigate = useNavigate();
  const setSelectedVersion = useActiveContextStore((s) => s.setSelectedVersion);
  // DEV-84: the task chip opens the task in the plan of Riadiace centrum.
  function openTask() {
    if (!run.task) return;
    setSelectedVersion({ versionId: run.task.version_id, versionNumber: run.task.version_number });
    navigate(`/riadiace-centrum?uloha=${encodeURIComponent(run.task.label)}`);
  }

  const look = STATE_LOOK[run.state] ?? UNKNOWN_LOOK;
  const Icon = look.icon;
  return (
    <li
      data-run={run.id}
      className="flex items-start gap-2 rounded-lg border border-[var(--color-border-default)] bg-[var(--color-surface)] p-3"
    >
      <Icon className={`mt-0.5 h-4 w-4 flex-shrink-0 ${look.tone} ${look.spin ? "animate-spin" : ""}`} aria-hidden />
      <div className="min-w-0 flex-1">
        <div className="flex items-start justify-between gap-2">
          <p className="min-w-0 break-words text-sm font-medium text-[var(--color-text-primary)]">{run.subject}</p>
          <a
            href={run.url}
            target="_blank"
            rel="noreferrer"
            aria-label={`Beh #${run.number} na GitHube`}
            title="Otvoriť na GitHube"
            className="flex flex-shrink-0 items-center justify-center rounded p-1 text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)] pointer-coarse:min-h-11 pointer-coarse:min-w-11"
          >
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
        </div>
        <p className="mt-0.5 text-xs text-[var(--color-text-secondary)]">
          <span className={`font-medium ${look.tone}`}>{run.state_label}</span> · {run.workflow} #{run.number} ·{" "}
          {run.event_label}
        </p>
        <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-[var(--color-text-muted)]">
          <span className="flex min-w-0 items-center gap-1 break-all">
            <GitBranch className="h-3 w-3 flex-shrink-0" aria-hidden />
            {run.branch}
          </span>
          <span className="font-mono text-[var(--color-role-code,currentColor)]">{run.sha.slice(0, 7)}</span>
          <span>{run.actor}</span>
          <span className="text-[var(--color-role-time,currentColor)]">{fmtDeployTime(run.created_at)}</span>
          {run.duration_seconds !== null && run.duration_seconds !== undefined && (
            <span>{duration(run.duration_seconds)}</span>
          )}
        </p>
        {run.failed_step &&
          (run.state === "proof" ? (
            <p className="mt-1 break-words text-xs text-[var(--color-text-secondary)]">
              Červený krok podľa plánu: {run.failed_step}
            </p>
          ) : (
            <p className="mt-1 break-words text-xs text-[var(--color-state-error-fg)]">
              Zlyhal krok: {run.failed_step}
            </p>
          ))}
        {(run.task || run.deployed.length > 0) && (
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            {run.task && (
              <button
                type="button"
                onClick={openTask}
                title={run.task.title}
                className="rounded-full border border-[var(--color-accent-primary)] px-2 py-0.5 text-[11px] text-[var(--color-accent-text)] hover:bg-[var(--color-surface-hover)] pointer-coarse:min-h-11 pointer-coarse:rounded-lg"
              >
                Úloha {run.task.label} · verzia <span className="text-[var(--color-role-version,currentColor)]">{run.task.version_number}</span>
              </button>
            )}
            {run.deployed.map((d) => (
              <span
                key={`${d.environment}-${d.customer}`}
                className="flex items-center gap-1 rounded-full bg-[var(--color-state-success-bg)] px-2 py-0.5 text-[11px] text-[var(--color-state-success-fg)]"
              >
                <Rocket className="h-3 w-3" aria-hidden />
                na {d.environment.toUpperCase()} · {d.customer} · <span className="text-[var(--color-role-version,currentColor)]">{d.version}</span>
              </span>
            ))}
          </div>
        )}
      </div>
    </li>
  );
}
