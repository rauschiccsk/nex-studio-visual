// DEV-980 / DEV-982 — the latest run of Skúšač UAT for the version in a customer's UAT, read again while it runs, with
// its start and stop: the UAT cards show what it found, SkusacBar runs it.
import { useCallback, useEffect, useState } from "react";

import { useWhenVisibleAgain } from "@/hooks/useWhenVisibleAgain";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { getSkusacRun, startSkusac, stopSkusac } from "@/services/api/skusac";
import { live, SKUSAC_POLL_MS } from "@/lib/skusac";
import type { SkusacRun } from "@/types/deploy";

export interface SkusacControl {
  run: SkusacRun | null;
  error: HumanError | null;
  busy: boolean;
  start: () => void;
  stop: () => void;
}

/** The latest run of Skúšač for the customer's version, read again while it runs; nothing is asked without a customer
 *  (a UAT tester does not get Skúšač's routes — DEV-769). */
export function useSkusacRun(customerId: string | null, version: string | null): SkusacControl {
  const [run, setRun] = useState<SkusacRun | null>(null);
  const [error, setError] = useState<HumanError | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    if (!customerId || !version) return;
    getSkusacRun(customerId, version)
      .then((found) => setRun(found))
      .catch((e: unknown) => setError(humanizeApiError(e, "Beh Skúšača sa nepodarilo načítať")));
  }, [customerId, version]);

  useEffect(() => {
    setRun(null);
    setError(null);
    load();
  }, [load]);

  const running = live(run);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(load, SKUSAC_POLL_MS);
    return () => clearInterval(timer);
  }, [running, load]);
  // DEV-1066 — a tab the browser froze in the background shows the run as it was; asked again the moment it is seen.
  useWhenVisibleAgain(load);

  const act = (what: () => Promise<SkusacRun>, phrase: string) => {
    setBusy(true);
    setError(null);
    what()
      .then((found) => setRun(found))
      .catch((e: unknown) => setError(humanizeApiError(e, phrase)))
      .finally(() => setBusy(false));
  };

  return {
    run,
    error,
    busy,
    start: () => {
      if (customerId && version) act(() => startSkusac(customerId, version), "Skúšača sa nepodarilo spustiť");
    },
    stop: () => {
      if (run) act(() => stopSkusac(run.id), "Skúšača sa nepodarilo zastaviť");
    },
  };
}
