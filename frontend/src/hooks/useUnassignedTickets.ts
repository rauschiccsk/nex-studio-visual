// DEV-1109 — the open tickets of the project no version solves yet, read from the source of the „Plane tikety“ tab with
// its rule (goesIntoAVersion), and the versions a ticket may still go into — the backend's answer (DEV-455), never a
// copy of it. ``reloadKey`` asks again after tickets were put in.
import { useEffect, useState } from "react";

import { goesIntoAVersion } from "@/lib/versionTickets";
import { listProjectPlaneTicketsApi, type PlaneTicket, type ProjectPlaneTickets } from "@/services/api/planeTickets";
import { humanizeApiError, type HumanError } from "@/services/apiError";

export interface UnassignedTickets {
  /** ``null`` until Plane answered. */
  tickets: PlaneTicket[] | null;
  openVersions: ProjectPlaneTickets["open_versions"];
  error: HumanError | null;
}

export function useUnassignedTickets(slug: string, reloadKey = 0): UnassignedTickets {
  const [found, setFound] = useState<UnassignedTickets>({ tickets: null, openVersions: [], error: null });

  useEffect(() => {
    if (!slug) return;
    let live = true;
    listProjectPlaneTicketsApi(slug, false)
      .then((res) => {
        if (live) setFound({ tickets: res.tickets.filter(goesIntoAVersion), openVersions: res.open_versions, error: null });
      })
      .catch((e: unknown) => {
        if (live) {
          setFound((was) => ({ ...was, error: humanizeApiError(e, "Tikety z Plane sa nepodarilo načítať") }));
        }
      });
    return () => {
      live = false;
    };
  }, [slug, reloadKey]);

  return found;
}
