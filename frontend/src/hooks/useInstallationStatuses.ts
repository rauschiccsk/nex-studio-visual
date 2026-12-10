// DEV-378, DEV-716 — whether the deployed installations live, asked a few at a time (SETTINGS.INSTALLATION_STATUS_CONCURRENCY:
// the server asks each installation at its own address, and a page of fifty must not ask fifty at once). Shared by
// Inštalácie and the board of Projekty.
import { useEffect, useState } from "react";
import { getInstallationStatusApi, type Environment, type InstallationStatus } from "@/services/api/installations";

export type Asked = InstallationStatus | "asking" | "unknown";
export type StatusTarget = readonly [customerId: string, environment: Environment];

export function statusKey(customerId: string, environment: Environment): string {
  return `${customerId}:${environment}`;
}

/** Asks every target whether it lives — ``limit`` at a time, in the order given; ``null`` asks nothing yet. */
export function useInstallationStatuses(targets: StatusTarget[] | null, limit: number): Record<string, Asked> {
  const [statuses, setStatuses] = useState<Record<string, Asked>>({});
  // The targets by value: a new array of the same installations asks nothing again.
  const key = targets === null ? null : targets.map(([id, env]) => statusKey(id, env)).join(",");
  useEffect(() => {
    if (key === null) return;
    const queue = key ? key.split(",").map((k) => k.split(":") as [string, Environment]) : [];
    let live = true;
    setStatuses(Object.fromEntries(queue.map(([id, env]) => [statusKey(id, env), "asking" as Asked])));
    const work = async () => {
      for (let next = queue.shift(); next && live; next = queue.shift()) {
        const [id, env] = next;
        let answer: Asked;
        try {
          answer = await getInstallationStatusApi(id, env);
        } catch {
          answer = "unknown";
        }
        if (live) setStatuses((s) => ({ ...s, [statusKey(id, env)]: answer }));
      }
    };
    void Promise.all(Array.from({ length: Math.max(1, limit) }, work));
    return () => {
      live = false;
    };
  }, [key, limit]);
  return statuses;
}
