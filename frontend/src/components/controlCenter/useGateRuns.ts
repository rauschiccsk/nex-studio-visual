import { useEffect, useState } from "react";

import { SETTINGS } from "@/config/settings";
import { getCiRuns, type CiRun, type CiRuns } from "@/services/api/ciRuns";

export interface GateRuns {
  /** The runs of the commit the version waits for, newest first, as the repository tab shows them. */
  runs: CiRun[];
  /** Why they are not GitHub's answer of now, with when they are from — ``null`` while they are. */
  stale: { error: string | null; fetchedAt: string | null } | null;
}

/**
 * DEV-1101 — the CI runs of the commit *sha* of project *slug*, while *active* (the version waits for its checks), from
 * the same answer the repository tab reads; asked again as often as the server asks GitHub. ``null`` while there is no
 * answer or none of its runs is of that commit — the caller then says the wait as before.
 */
export function useGateRuns(slug: string | null, sha: string | null | undefined, active: boolean): GateRuns | null {
  const [listing, setListing] = useState<CiRuns | null>(null);

  useEffect(() => {
    setListing(null);
    if (!active || !slug || !sha) return;
    let alive = true;
    let timer: number | undefined;
    const load = () => {
      Promise.resolve()
        .then(() => getCiRuns(slug))
        .then((answer) => {
          if (!alive) return;
          setListing(answer);
          timer = window.setTimeout(load, answer.refresh_seconds * 1000);
        })
        .catch(() => {
          if (alive) timer = window.setTimeout(load, SETTINGS.CI_GATE_RUNS_RETRY_MS);
        });
    };
    load();
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [active, slug, sha]);

  if (!listing || !sha) return null;
  const runs = listing.runs.filter((run) => run.sha === sha);
  if (runs.length === 0) return null;
  return {
    runs,
    stale: listing.stale ? { error: listing.error ?? null, fetchedAt: listing.fetched_at ?? null } : null,
  };
}
